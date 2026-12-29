"""Adjustment factors implied by the exchanges' own prices (both NSE and BSE).

Each UDiFF row carries `prev_close`, the exchange's base price for the session, which the exchange resets on
an ex-date for splits, bonuses and similar. So the implied factor on session t is
    f_t = prev_close_t / close_(t-1)
(1.0 when nothing happened). This needs no corporate-action feed, so BSE-only securities are covered the same
way as NSE ones. An action feed (NSE `bc` files, NSE API, later BSE) classifies the events, it does not create them.

Adjusted price at t = close_t x product of f_s for every later session s. A feature at signal time T must only use
factors with s <= T: `adjust_as_of` does this, so a past signal never sees a later split.
A reset that matches a filed bonus or split (NSE's and BSE's corporate actions, `expected_factors`) or, where none is
filed, a reset above 5% that matches a clean split/bonus/consolidation ratio is `split_bonus` (`kind_basis` says
which). A reset by the exchange on the ex-date of a filed demerger or scheme of arrangement is `demerger` (basis
`action_base_price`); where the exchange did not reset it, a filed demerger whose ex-date close moved more than 5% is
`demerger` at close / previous close (basis `action_close`, owner directive 20 Nov 2026). Split_bonus and demerger
are applied (KIND_ADJUSTED). Other large resets (`other_large`:
rights without filed terms, unfiled demergers, relistings, series moves, special dividends) and small ones (`minor`, mostly cash
dividends) are counted, never applied.

Audit 22 Oct 2026: in the UDiFF files the base price is in fact NOT reset for bonuses and splits (HDFCAMC 1:1 bonus,
NSE 26 Nov 2025: PrvsClsgPric 5,336.50 = the day before's close), and a split comes with a new ISIN (BLSE INE0NLT01010
-> INE0NLT01028 on 06 Oct 2026), so neither left a factor: 169 of the 170 splits and bonuses filed since May 2025 went
unadjusted. Now `bridge_isins` carries the old ISIN's prints under the new one, and a filed bonus or split whose day
moved by its factor is applied (`action_price`).
"""
from __future__ import annotations

import re

import numpy as np
import pandas as pd

from .rights_terms import correct

STRUCTURAL = 0.05      # |f - 1| above this = a large base-price reset (config)
MINOR = 0.001          # |f - 1| above this but below STRUCTURAL = minor
RATIO_TOL = 0.015      # a reset within 1.5% of a clean split/bonus ratio counts as one
# The kinds applied to prices: splits and bonuses (owner directive), and a demerger or scheme of arrangement only
# where it is filed (NSE 'Demerger', BSE 'Spin Off' / 'Scheme of Arrangement') AND the exchange itself reset the
# base price on its ex-date, so the factor is the exchange's own base price over our previous close (basis
# `action_base_price`), never one read from the day's move. Audit 20 Nov 2026: in the UDiFF files NSE and BSE did
# not reset the base price for any demerger in the product window (VEDL 30 Apr 2026: PrvsClsgPric 773.60 = 29 Apr's
# close on NSE, 773.25 on BSE; it closed 271.55), so none is applied yet; they are named in the price-jump audit
# (`scheme_not_adjusted`).
# Owner directive (20 Nov 2026, later the same day): a filed demerger IS adjusted, at the closing price of its
# ex-date: factor = close on the ex-date / previous close (basis `action_close`) where the exchange did not reset the
# base price (it reset none in the product window), or the exchange's own base price where it did. The factor takes
# in that day's trading move as well as the demerger; the ex-date open (the special pre-open price discovery) would
# leave it out, but the directive is the close.
# Owner's clean-data order (27 Dec 2026): a rights issue below the market is adjusted too, by the arithmetic every price
# vendor uses and never by the day's move: factor = (held x last close + new x issue price) / (held + new) / last close,
# from the filed ratio and issue price (basis `rights_terms`), only where the day's own move agrees. SADHNANIQ
# (18 Feb 2026) had read as a 70% fall. BSE's action list prints no terms; the company's listing filing on BSE does
# (collectors/bse/rights.py), so a rights issue only BSE names is adjusted once that is filed, weeks after its ex-date.
KIND_ADJUSTED = ('split_bonus', 'demerger', 'rights')
SCHEME_PURPOSES = ('demerger', 'scheme')   # filed purposes whose base-price reset is applied (collectors parsers)
MOVE_TOL = 1.25        # a filed factor is applied on an unreset base price when close / previous close is within this of it
BRIDGE_GAP_DAYS = 10   # an ISIN that replaces another (a split) prints within this many days of the old one's last print
# Series printed beside a security's own market that are not its price: NSE's block deal window ('BL') and its T+0
# settlement segment ('T0'). Audit 19 Nov 2026: IIFL Finance (INE530B01024) printed BL on 30 Jul 2026 at 590.00 with
# a base price of 334.25 and more value (Rs 374 Cr) than EQ (Rs 235 Cr, close 607.85, base 595.10). The most traded
# series won the session, 334.25 / 595.10 = 0.5617 sat within 1.1% of a 5:4 bonus (5/9) and was applied: the site's
# line fell to ~330 before 30 Jul and showed "Up 131.7% in a year". These rows never make a session or a close;
# `side_series_rows` counts them (reason `side_window_series`).
SIDE_SERIES = {'NSE': frozenset({'BL', 'T0'})}
SCHEME_FALL = 0.75      # ten-year history only: close / previous close under this on a filed scheme's ex-date, past the widest band (20%)
ACTION_GAP_DAYS = 31    # a filed bonus or split is priced from the close across a gap of up to this many days
MISSING_SHARE = 0.5     # an exchange-date where this share of base prices disagree with our previous close ...
MISSING_MIN_ROWS = 100  # ... of at least this many securities follows a session the layer does not hold


# Bonus n:h (n new shares for every h held) moves the price by h/(h+n). Boards use small n and h, and h of 6 or 10
# beside 1-5 (1:6, 1:10, 3:10, 7:10, 11:10 are on NSE's lists; audit W7). h of 7, 8 or 9 is left out of the guess:
# with them almost any reset lands within the tolerance of some ratio (0.73 is 8/11 within 0.4%). A filed action
# (`expected_factors`) covers every ratio, whatever h.
BONUS_HELD = (1, 2, 3, 4, 5, 6, 10)


def _clean_ratios() -> np.ndarray:
    """Factors a split, bonus or consolidation produces: 1/k (split into k), k (consolidation), a/(a+b) (bonus b
    for a held, a and b up to 5), and h/(h+n) for a bonus n:h with h in BONUS_HELD and n up to h + 1."""
    r = {1 / k for k in range(2, 21)} | {float(k) for k in range(2, 21)}
    r |= {a / (a + b) for a in range(1, 6) for b in range(1, 6)}
    r |= {h / (h + n) for h in BONUS_HELD for n in range(1, h + 2)}
    return np.array(sorted(r))


_RATIOS = _clean_ratios()


def is_clean_ratio(f: np.ndarray) -> np.ndarray:
    f = np.asarray(f, dtype=float)
    d = np.abs(f[:, None] / _RATIOS[None, :] - 1)
    return np.nanmin(np.where(np.isnan(f)[:, None], np.inf, d), axis=1) <= RATIO_TOL


def _ratio_factor(ratio) -> float:
    """'n:h' (n new for h held, NSE's and BSE's wording 'Bonus 1:3') -> h / (h + n)."""
    try:
        n, h = (float(x) for x in str(ratio).split(':'))
    except (TypeError, ValueError):
        return np.nan
    return h / (h + n) if n > 0 and h > 0 else np.nan


# The filed line itself, for what the parsed columns leave out (audit 26 Dec 2026, ten years of NSE actions): in 2016 a
# split reads 'Fv Splt Frm Rs 10 To Re 1' (JSWSTEEL 4 Jan 2017), and a bonus and a split of one day are one line,
# 'Bonus 1:1/Face Value Split (Sub-Division) - From Rs 10/- Per Share To Rs 2/- Per Share' (BAJFINANCE 8 Sep 2016), kept as a bonus.
SPLIT_LINE = re.compile(r'(?:spli?t|sub-?\s*division).*?\bfro?m\s+r[se]\.?\s*(\d+(?:\.\d+)?).*?\bto\s+r[se]\.?\s*(\d+(?:\.\d+)?)', re.I | re.S)


def _split_in(subject) -> float:
    m = SPLIT_LINE.search(str(subject or ''))
    a, b = (float(m.group(1)), float(m.group(2))) if m else (0, 0)
    return b / a if a > 0 and b > 0 else np.nan


def expected_factors(actions: pd.DataFrame | None) -> pd.DataFrame:
    """Filed corporate actions (clean `actions` / `bse_actions`: isin, purpose, ex_date, ratio, face_value_from,
    face_value_to) -> one row per ISIN and ex-date: `expected` = the product of the factors of its bonuses
    (h/(h+n)) and splits (to/from face value), NaN when the date has no bonus or split, `split_bonus` (bool) and
    `scheme` (a demerger or scheme of arrangement filed that day, SCHEME_PURPOSES), `rights_new` and `rights_price` (new shares
    per share held and the issue price of a rights issue whose terms are filed). A date with only a dividend,
    rights or buyback is kept: it says the reset that day is not a bonus or split."""
    cols = ['isin', 'ex_date', 'expected', 'split_bonus', 'scheme', 'demerger', 'rights_new', 'rights_price']
    if actions is None or actions.empty or not {'isin', 'purpose', 'ex_date'} <= set(actions.columns):
        return pd.DataFrame(columns=cols)
    a = correct(actions).copy()
    a['ex_date'] = pd.to_datetime(a['ex_date'], errors='coerce').dt.normalize()
    a = a.dropna(subset=['isin', 'ex_date'])
    a = a[a['isin'].astype(str).str.strip() != '']
    purpose = a['purpose'].astype(str).str.lower()
    ratio = a['ratio'] if 'ratio' in a else pd.Series(None, index=a.index)
    if 'subject' in a:      # bonus preference shares or debentures leave the share count as it was (TVS Holdings, 46 NCRPS for 1; Siyaram Silk)
        ratio = ratio.mask(purpose.eq('bonus') & a['subject'].astype(str).str.contains(r'preference|\bncr?ps\b|\bncds?\b|debenture', case=False, regex=True))
    fv_from = pd.to_numeric(a['face_value_from'], errors='coerce') if 'face_value_from' in a else np.nan
    fv_to = pd.to_numeric(a['face_value_to'], errors='coerce') if 'face_value_to' in a else np.nan
    a['_f'] = np.where(purpose.eq('bonus'), ratio.map(_ratio_factor),
                       np.where(purpose.eq('split'), fv_to / fv_from, np.nan))
    if 'subject' in a:
        # a split read from the line is its own row, so one that is also filed separately still counts once
        line = a['subject'].map(_split_in)
        unread = purpose.eq('split') & a['_f'].isna()
        a.loc[unread, '_f'] = line[unread]
        more = a[line.notna() & ~purpose.eq('split')].assign(purpose='split', _f=line)
        a = a[~((purpose.eq('other') | a['purpose'].isna()) & line.notna())]
        a = pd.concat([a, more], ignore_index=True) if len(more) else a
        purpose = a['purpose'].astype(str).str.lower()
    a['_f'] = a['_f'].round(9)
    a['_sb'] = purpose.isin(['bonus', 'split'])
    a['_sch'] = purpose.isin(SCHEME_PURPOSES)
    a['_dem'] = purpose.eq('demerger')
    issue = pd.to_numeric(a['rights_issue_price'], errors='coerce') if 'rights_issue_price' in a else np.nan
    keep = a['ratio'].map(_ratio_factor) if 'ratio' in a else pd.Series(np.nan, index=a.index)
    a['_rp'] = pd.Series(issue, index=a.index).where(purpose.eq('rights') & keep.notna())
    a['_rn'] = (1 / keep - 1).where(a['_rp'] > 0)
    # One filing seen twice (NSE and BSE, or two captures) counts once per purpose.
    a = a.drop_duplicates(['isin', 'ex_date', 'purpose', '_f', '_rp', '_rn'])   # terms filed with one exchange only are kept
    g = a.groupby(['isin', 'ex_date'])
    out = pd.DataFrame({'expected': g['_f'].apply(lambda s: s.prod() if s.notna().any() else np.nan),
                        'split_bonus': g['_sb'].any(), 'scheme': g['_sch'].any(),
                        'demerger': g['_dem'].any(), 'rights_new': g['_rn'].max(), 'rights_price': g['_rp'].max()}).reset_index()
    out.loc[~out['split_bonus'], 'expected'] = np.nan
    return out[cols]


def is_side_series(prices: pd.DataFrame) -> pd.Series:
    """True for a row of a side-window series (SIDE_SERIES): a block window or T+0 print, not the day's price."""
    if prices is None or prices.empty or not {'exchange', 'series'} <= set(prices.columns):
        return pd.Series(False, index=getattr(prices, 'index', None), dtype=bool)
    ex = prices['exchange'].astype(str).str.upper()
    se = prices['series'].astype(str).str.strip().str.upper()
    out = pd.Series(False, index=prices.index)
    for e, names in SIDE_SERIES.items():
        out |= ex.eq(e) & se.isin(names)
    return out


def regular_series(prices: pd.DataFrame) -> pd.DataFrame:
    """The rows that can be a security's price for the day: every series but the side windows (SIDE_SERIES)."""
    if prices is None or prices.empty:
        return prices
    return prices[~is_side_series(prices)]


def side_series_rows(prices: pd.DataFrame) -> dict:
    """Counted reason `side_window_series`: rows left out of every session and close, by exchange and series, and
    the sessions where such a row had more traded value than every regular series (where it used to be taken)."""
    side = is_side_series(prices)
    if not side.any():
        return {'rows': 0, 'by_series': {}, 'would_have_won': 0}
    p = prices.assign(_side=side, _v=prices['value'].fillna(0) if 'value' in prices else 0)
    top = p.sort_values('_v', ascending=False).drop_duplicates(['exchange', 'isin', 'date'])
    return {'rows': int(side.sum()),
            'by_series': {f'{e}:{s}': int(n) for (e, s), n in p[side].groupby(['exchange', 'series']).size().items()},
            'would_have_won': int(top['_side'].sum())}


def session_frame(prices: pd.DataFrame) -> pd.DataFrame:
    """One row per exchange, ISIN and date: the most traded regular series that day (never a side window,
    SIDE_SERIES)."""
    p = regular_series(prices).dropna(subset=['date', 'close']).copy()
    p = p[p['isin'] != '']
    p['value'] = p['value'].fillna(0)
    p = p.sort_values(['exchange', 'isin', 'date', 'value'], ascending=[True, True, True, False])
    return p.drop_duplicates(['exchange', 'isin', 'date']).reset_index(drop=True)


def bridge_isins(prices: pd.DataFrame, max_gap_days: int = BRIDGE_GAP_DAYS) -> tuple[pd.DataFrame, dict]:
    """(prices, {old ISIN: new ISIN}). A face-value split gives the share a new ISIN: on NSE BLSE printed under
    INE0NLT01010 to 03 Oct 2026 and under INE0NLT01028 from 06 Oct, BANSALWIRE INE0B9K01025 -> INE0B9K01033 (audit
    22 Oct). The new ISIN's history then starts on the ex-date, with no previous close to measure the split by. Where,
    on one exchange, one symbol's prints move from ISIN A to ISIN B of the same issuer and security type (the first
    nine characters, 'INE0NLT01'), A's last print is before B's first and within `max_gap_days`, A's prints are added
    again under B (A keeps its own), so B's line is whole and the split is measured on B's first session."""
    cols = ['exchange', 'symbol', 'isin', 'date']
    if prices is None or prices.empty or not set(cols) <= set(prices.columns):
        return prices, {}
    p = prices.dropna(subset=cols)
    p = p[(p['isin'].astype(str).str.len() == 12) & (p['symbol'].astype(str).str.strip() != '')]
    span = p.groupby(['exchange', 'symbol', 'isin'], sort=False)['date'].agg(['min', 'max']).reset_index()
    links, extra, had = {}, [], {}     # had: (exchange, ISIN) -> the prints it took from the ISINs before it
    for (ex, _), g in span.groupby(['exchange', 'symbol'], sort=False):
        if len(g) < 2:
            continue
        g = g.sort_values('min')
        for a, b in zip(g.itertuples(), g.iloc[1:].itertuples()):
            gap = (b.min - a.max).days
            if a.isin[:9] != b.isin[:9] or not (0 < gap <= max_gap_days) or links.get(a.isin, b.isin) != b.isin:
                continue
            links[a.isin] = b.isin
            own = prices[(prices['exchange'] == ex) & (prices['isin'] == a.isin) & (prices['date'] < b.min)]
            # split twice, A to B to C: C takes A's prints too, not only B's (26 Dec 2026)
            moved = pd.concat([had[ex, a.isin], own] if (ex, a.isin) in had else [own]).assign(isin=b.isin)
            had[ex, b.isin] = moved
            extra.append(moved)
    if not extra:
        return prices, {}
    return pd.concat([prices, *extra], ignore_index=True), links


def final_isin(links: dict) -> dict:
    """{old ISIN: the ISIN its line trades under now}, following A to B to C."""
    out = {}
    for a in links:
        b, seen = a, {a}
        while b in links and links[b] not in seen:
            b = links[b]
            seen.add(b)
        out[a] = b
    return out


def _action_on_session(s: pd.DataFrame, exp: pd.DataFrame) -> pd.DataFrame:
    """Per session row: the filed action whose ex-date falls after the previous print and on or before this one
    (an illiquid stock may not trade on the ex-date itself). Columns `expected`, `split_bonus`, `scheme`,
    `has_action`."""
    out = pd.DataFrame({'expected': np.nan, 'split_bonus': False, 'scheme': False, 'demerger': False, 'has_action': False,
                        'rights_new': np.nan, 'rights_price': np.nan},
                       index=s.index)
    if exp.empty:
        return out
    left = s[['isin', 'date', 'last_date']].assign(_i=np.arange(len(s)))
    left = left[left['isin'].isin(set(exp['isin']))]
    m = left.merge(exp, on='isin', how='inner')
    m = m[(m['ex_date'] <= m['date']) & (m['last_date'].isna() | (m['ex_date'] > m['last_date']))]
    if m.empty:
        return out
    m = m.sort_values(['_i', 'split_bonus'], ascending=[True, False]).drop_duplicates('_i')
    rows = s.index[m['_i'].to_numpy()]
    out.loc[rows, 'expected'] = m['expected'].to_numpy()
    out.loc[rows, 'split_bonus'] = m['split_bonus'].to_numpy().astype(bool)
    for c in ('rights_new', 'rights_price'):
        if c in m:
            out.loc[rows, c] = m[c].to_numpy(dtype=float)
    if 'scheme' in m:
        out.loc[rows, 'scheme'] = m['scheme'].fillna(False).to_numpy().astype(bool)
    if 'demerger' in m:
        out.loc[rows, 'demerger'] = m['demerger'].fillna(False).to_numpy().astype(bool)
    out.loc[rows, 'has_action'] = True
    return out


def implied_factors(prices: pd.DataFrame, max_gap_days: int = 10, actions: pd.DataFrame | None = None,
                    scheme_fall: float | None = None) -> pd.DataFrame:
    """Per exchange, ISIN and session: `factor` (None when the previous print is missing or too old), `kind` and
    `kind_basis`. With `actions` (the filed corporate actions, `expected_factors`), a session whose reset falls on a
    filed bonus or split is `split_bonus` when the factor is within RATIO_TOL of the filed ratio (basis `action`,
    even under the 5% line: a 1:20 bonus moves the price 4.8%), and not adjusted when it differs
    (`action_mismatch`); a large reset on a date with only a dividend, rights or buyback filed is never taken for
    a bonus (`action_not_split_bonus`: a 20% special dividend is 0.8, the factor of a 1:4 bonus). Where no action
    is filed (BSE-only names, dates before the action history), the clean-ratio guess decides (`ratio`). A filed
    demerger or scheme with a base-price reset by the exchange is `demerger` (basis `action_base_price`)."""
    s = session_frame(prices).sort_values(['exchange', 'isin', 'date'])
    g = s.groupby(['exchange', 'isin'], sort=False)
    s['last_close'] = g['close'].shift(1)
    s['last_date'] = g['date'].shift(1)
    gap = (s['date'] - s['last_date']).dt.days
    usable = s['last_close'].notna() & s['prev_close'].notna() & (s['last_close'] > 0) & (gap <= max_gap_days)
    s['factor'] = np.where(usable, s['prev_close'] / s['last_close'], np.nan)
    dev = (s['factor'] - 1).abs()
    big = (dev > STRUCTURAL).to_numpy()
    clean = is_clean_ratio(s['factor'].to_numpy())
    s['kind'] = np.select([big & clean, big, (dev > MINOR).to_numpy(), s['factor'].notna().to_numpy()],
                          ['split_bonus', 'other_large', 'minor', 'none'], 'unknown')
    s['kind_basis'] = np.where(big & clean, 'ratio', '')
    # A guessed ratio (nothing filed) must show in the day's own prices too: when the exchange really resets the base
    # price for a split or bonus, the close moves with it (close / previous close near the factor; a day's band is at
    # most 20%). A base price that moved while the close did not is no split (counted, `ratio_price_disagrees`).
    with np.errstate(invalid='ignore', divide='ignore'):
        day_move = (s['close'] / s['last_close']).where(usable).to_numpy(dtype=float)
        follows = np.abs(np.log(day_move / s['factor'].to_numpy(dtype=float))) <= np.log(MOVE_TOL)
    lone = (s['kind_basis'] == 'ratio').to_numpy() & ~follows
    s.loc[lone, 'kind'], s.loc[lone, 'kind_basis'] = 'other_large', 'ratio_price_disagrees'
    act = _action_on_session(s, expected_factors(actions))
    has, sb = act['has_action'].to_numpy(dtype=bool), act['split_bonus'].to_numpy(dtype=bool)
    with np.errstate(invalid='ignore', divide='ignore'):
        near = np.abs(s['factor'].to_numpy(dtype=float) / act['expected'].to_numpy(dtype=float) - 1) <= RATIO_TOL
    moved = (dev > MINOR).to_numpy()
    filed = has & sb & near & moved
    s.loc[filed, 'kind'], s.loc[filed, 'kind_basis'] = 'split_bonus', 'action'
    mismatch = has & sb & ~near & big
    s.loc[mismatch, 'kind'], s.loc[mismatch, 'kind_basis'] = 'other_large', 'action_mismatch'
    other = has & ~sb & big
    s.loc[other, 'kind'], s.loc[other, 'kind_basis'] = 'other_large', 'action_not_split_bonus'
    # A filed demerger or scheme of arrangement (SCHEME_PURPOSES) whose ex-date the exchange marked by resetting the
    # base price (more than STRUCTURAL off our previous close, and the close moving with it): the factor is the
    # exchange's base price over the previous close, `demerger`, basis `action_base_price`. A move with no reset of
    # the base price gives no factor: the ratio is never read from the day's move (price_jumps `scheme_not_adjusted`).
    sch = act['scheme'].to_numpy(dtype=bool)
    demerged = has & sch & ~sb & big & follows
    s.loc[demerged, 'kind'], s.loc[demerged, 'kind_basis'] = 'demerger', 'action_base_price'
    # The UDiFF bhavcopy does NOT reset the base price on a bonus or split ex-date (audit 22 Oct: NSE's file of
    # 26 Nov 2025 prints HDFCAMC's PrvsClsgPric 5,336.50, the close before its 1:1 bonus, and closes it at 2,679;
    # Thyrocare 1,475.10 then 495.70 on its 1:2 bonus of 28 Nov 2025). So where the base price was not reset, a
    # filed bonus or split is applied at its filed factor when the day's own move agrees with it (close over the
    # previous close within MOVE_TOL of the factor: a day's band is at most 20%); basis `action_price`.
    # Audit 19 Nov 2026: a split's new ISIN prints its first session with no base price (KSE 28 Oct 2025, KDGREEN,
    # INDTONER, SUNRAKSHAK), and an illiquid stock may not print for more than `max_gap_days` around a bonus (VEGA,
    # 12 days): those filed actions left no factor and the lines fell 80-90% on the site. A filed bonus or split is
    # therefore priced from the close alone whenever the base price is missing or not reset, within ACTION_GAP_DAYS.
    exp = act['expected'].to_numpy(dtype=float)
    movable = s['last_close'].notna() & (s['last_close'] > 0) & (gap <= ACTION_GAP_DAYS)
    with np.errstate(invalid='ignore', divide='ignore'):
        move = (s['close'] / s['last_close']).where(movable).to_numpy(dtype=float)
        agrees = np.abs(np.log(move / exp)) <= np.log(MOVE_TOL)
        base = (s['prev_close'] / s['last_close']).where(movable & (s['prev_close'] > 0))
    not_reset = (base.isna() | ((base - 1).abs() <= MINOR)).to_numpy() & movable.to_numpy()
    priced = has & sb & ~near & not_reset & agrees & np.isfinite(exp)
    s.loc[priced, 'factor'] = exp[priced]
    s.loc[priced, 'kind'], s.loc[priced, 'kind_basis'] = 'split_bonus', 'action_price'
    # A filed demerger the exchange did not mark with a base-price reset (VEDL 30 Apr 2026, SKFINDIA 15 Oct 2025, TMPV
    # 14 Oct 2025 ...): owner directive 20 Nov 2026, adjusted at the ex-date's closing price, factor = close / previous
    # close (basis `action_close`), when the move is more than STRUCTURAL and the previous print is within
    # ACTION_GAP_DAYS. A demerger with no move that large (a small spin-off) is left as printed.
    dem = act['demerger'].to_numpy(dtype=bool)
    # 'Scheme Of Arrangement' alone is how NSE filed most demergers before 2019 (CGPOWER 15 Mar 2016, ORIENTPPR 11 Jan 2018, IIFL 30 May
    # 2019). The ten-year history (`scheme_fall`, longtest.adjusted) takes it as one when the ex-date's fall is past any day's band;
    # the live site does not (owner directive 20 Nov 2026: filed demergers only).
    if scheme_fall is not None:
        dem = dem | (sch & (move < scheme_fall))
    closed = has & dem & ~sb & ~demerged & not_reset & np.isfinite(move) & (np.abs(move - 1) > STRUCTURAL)
    s.loc[closed, 'factor'] = move[closed]
    s.loc[closed, 'kind'], s.loc[closed, 'kind_basis'] = 'demerger', 'action_close'
    # A rights issue whose terms are filed: the price after it is the average of the shares held and the new ones.
    new, issue, last = act['rights_new'].to_numpy(dtype=float), act['rights_price'].to_numpy(dtype=float), s['last_close'].to_numpy(dtype=float)
    with np.errstate(invalid='ignore', divide='ignore'):
        terms = (last + new * issue) / ((1 + new) * last)
        fits = np.abs(np.log(move / terms)) <= np.log(MOVE_TOL)
    righted = has & ~sb & ~demerged & ~closed & (terms < 1 - MINOR) & fits
    s.loc[righted, 'factor'] = terms[righted]
    s.loc[righted, 'kind'], s.loc[righted, 'kind_basis'] = 'rights', 'rights_terms'
    # A session whose base price differs from our previous close for most securities on the exchange means the
    # layer lacks the session before it (audit 19 Nov 2026: the Sunday sessions of 1 Feb 2026, Budget day, and of
    # 8 Nov 2026, Muhurat; 2 Feb and 9 Nov then showed 20% 'resets', the upper circuit of the missing day, and IIFL a
    # 10:11 'bonus' of 0.8998). No factor is measured across it: `previous_session_missing`.
    lost = missing_previous_session(s)
    s.loc[lost, 'factor'], s.loc[lost, 'kind'], s.loc[lost, 'kind_basis'] = np.nan, 'unknown', 'previous_session_missing'
    return s[['exchange', 'isin', 'symbol', 'date', 'close', 'prev_close', 'last_close', 'factor', 'kind',
              'kind_basis']]


def missing_previous_session(s: pd.DataFrame) -> np.ndarray:
    """Per session row of `implied_factors`: True on an exchange-date where at least MISSING_SHARE of at least
    MISSING_MIN_ROWS measurable rows have a base price off our previous close by more than MINOR (a cash dividend
    resets a few percent of securities on a normal day; a session missing from the layer resets nearly all)."""
    with np.errstate(invalid='ignore', divide='ignore'):
        base = (s['prev_close'] / s['last_close']).where(s['last_close'] > 0)
    d = pd.DataFrame({'exchange': s['exchange'], 'date': s['date'], 'n': base.notna(), 'off': (base - 1).abs() > MINOR})
    g = d.groupby(['exchange', 'date'])[['n', 'off']].transform('sum')
    return ((g['n'] >= MISSING_MIN_ROWS) & (g['off'] >= MISSING_SHARE * g['n'])).to_numpy()


def adjust_as_of(factors: pd.DataFrame, closes: pd.DataFrame, as_of, kinds=KIND_ADJUSTED) -> pd.DataFrame:
    """Adjust `closes` (exchange, isin, date, close) using only factors dated <= as_of."""
    f = factors[(factors['date'] <= pd.Timestamp(as_of)) & factors['kind'].isin(kinds)]
    f = f[['exchange', 'isin', 'date', 'factor']]
    out = closes[closes['date'] <= pd.Timestamp(as_of)].copy().sort_values(['exchange', 'isin', 'date'])
    out['adj_close'] = out['close']
    for (ex, isin), grp in f.groupby(['exchange', 'isin']):
        mask = (out['exchange'] == ex) & (out['isin'] == isin)
        d = out.loc[mask, 'date']
        mult = pd.Series(1.0, index=d.index)
        for fd, fv in zip(grp['date'], grp['factor']):
            mult[d < fd] *= fv
        out.loc[mask, 'adj_close'] = out.loc[mask, 'close'] * mult
    return out


def coverage(factors: pd.DataFrame) -> dict:
    return {'sessions': int(len(factors)), 'with_factor': int(factors['factor'].notna().sum()),
            'split_bonus': int((factors['kind'] == 'split_bonus').sum()),
            'demerger': int((factors['kind'] == 'demerger').sum()),
            'rights': int((factors['kind'] == 'rights').sum()),
            'other_large_not_adjusted': int((factors['kind'] == 'other_large').sum()), 'minor': int((factors['kind'] == 'minor').sum()),
            'unknown': int((factors['kind'] == 'unknown').sum()),
            'by_basis': ({str(k): int(v) for k, v in factors.loc[factors['kind_basis'] != '', 'kind_basis']
                          .value_counts().items()} if 'kind_basis' in factors else {})}


def inherit_nse(factors: pd.DataFrame) -> pd.DataFrame:
    """Dual-listed ISINs: BSE rows take the NSE factor and kind for the same date (owner directive: one verified
    adjustment per security). BSE-only ISINs keep their own factors; a BSE reset that is not a clean ratio stays unadjusted."""
    cols = ['factor', 'kind'] + (['kind_basis'] if 'kind_basis' in factors else [])
    ren = {c: f'n_{c}' for c in cols}
    nse = factors[factors['exchange'] == 'NSE'][['isin', 'date'] + cols].rename(columns=ren)
    nse['_on_nse'] = True
    out = factors.merge(nse, on=['isin', 'date'], how='left')
    # Only on a date NSE printed: a company that listed on NSE later, or a day NSE has no print, keeps BSE's own
    # factor (audit 19 Nov 2026: KSE's split of 28 Oct 2025 and PANORAMA's 5:2 bonus of 05 Dec 2025, BSE-only then
    # and on NSE from Aug 2026, took NSE's missing factor and were never adjusted).
    take = (out['exchange'] == 'BSE') & out['_on_nse'].eq(True)
    out = out.drop(columns=['_on_nse'])
    out.loc[take, 'factor'] = out.loc[take, 'n_factor']
    out.loc[take, 'kind'] = out.loc[take, 'n_kind'].fillna('unknown')
    if 'kind_basis' in factors:
        out.loc[take, 'kind_basis'] = out.loc[take, 'n_kind_basis'].fillna('')
    return out.drop(columns=list(ren.values()))
