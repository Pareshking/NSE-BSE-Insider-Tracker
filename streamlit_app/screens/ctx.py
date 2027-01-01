"""Everything a page needs: the clean tables, the eligible insider trades and
the 'as of' date (the latest filing in the data, never the wall clock). Built
again when one of its files changed, and shared by every visitor and page run, not copied per
run (copies per run put the site over its memory limit): pages copy a frame
before changing it."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
import streamlit as st
from data import store

from insiders_clean import issues as issue_clean
from insiders_clean import same_day, signals, slim
from insiders_clean.calendar import DISCLOSURE_LIMIT_SESSIONS
from insiders_clean.bse_events import with_bse


@dataclass
class Ctx:
    trades: pd.DataFrame        # all clean insider filings
    eligible: pd.DataFrame      # open-market, primary, not held back
    deals: pd.DataFrame
    securities: pd.DataFrame
    sast: pd.DataFrame          # NSE's, plus BSE rows NSE has not got (listed_on 'bse')
    actions: pd.DataFrame
    meetings: pd.DataFrame
    shareholding: pd.DataFrame
    preferential: pd.DataFrame  # NSE preferential issue records, both stages, linked where certain
    rights: pd.DataFrame
    prices: pd.DataFrame        # per ISIN: latest_close, high_52w, pct_off_high, last_date
    ref: pd.Timestamp | None
    latest: dict
    marks: dict | None = None   # ISIN -> [(day made public, side)], for the sparklines
    results: pd.DataFrame | None = None   # NSE results (columns the cards use), for the size against the last full year
    encumbrances: pd.DataFrame | None = None   # SAST Reg 31 events: the lender on the pledge rows
    filed: pd.DataFrame | None = None   # stake filings read the same day, also in `sast` until an exchange's list has them


def _now() -> pd.Timestamp:
    return pd.Timestamp.now(tz='Asia/Kolkata')


def looking_from(ctx: Ctx, now=None) -> pd.Timestamp:
    """The day a page that looks ahead counts from: today in India, while the data is at most ten days behind it. `ctx.ref`
    is the last day with a filing, so on a Monday morning it is still Friday, and the Calendar called Friday's events
    "today" (28 Dec 2026). Older data (a test's fixture, a stopped collector) keeps its own last day."""
    ref = pd.Timestamp(ctx.ref).normalize()
    day = (_now() if now is None else pd.Timestamp(now)).tz_localize(None).normalize()
    return day if 0 <= (day - ref).days <= 10 else ref


def _display_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Columns only the pages use: value in crores, exchange in capitals. On a shallow copy: the table's
    other columns stay shared with the store's cached one, not held twice (setting a column replaces it in
    this frame only)."""
    if df.empty:
        return df
    df = df.copy(deep=False)
    if 'value' in df:
        df['value_cr'] = pd.to_numeric(df['value'], errors='coerce') / 1e7
    if 'listed_on' in df:
        df['listed_on'] = df['listed_on'].astype(str).str.upper()
    return df


def load() -> Ctx:
    return store._keep('ctx', MADE_OF, _shared, full=lambda c: not c.trades.empty)


# The tables below are built again when one of these files changed, not every ten minutes.
MADE_OF = tuple(dict.fromkeys(f for t in ('insider_trades', 'deals', 'shareholding', 'bse_shareholding', 'securities', 'sast',
                                          'bse_sast', 'actions', 'bse_actions', 'meetings', 'preferential', 'rights', 'results',
                                          'encumbrances', 'filed_stakes', 'filed_pledges', 'coming_actions', 'bse_coming_actions') for f in store._files(t))) + (
    'artifacts/prices_summary_slim.parquet', 'artifacts/price_history.parquet', 'clean/latest.json')


def _shared() -> Ctx:
    """Kept by `store._keep`, by the tags of its files. Until 29 Dec 2026 st.cache_resource kept it under an argument named `_made_of`;
    Streamlit leaves names that start with an underscore out of the key, so the main pages showed the first copy until a restart.
    What pages worked out from the copy before goes with it: they keep it by the last filing day, the same after a second run in a day."""
    from screens import facts
    st.cache_data.clear()
    facts._day.clear()
    facts._index.clear()
    store.prefetch()   # every object a first visit reads, from R2 at once rather than one by one
    trades = _display_columns(store.table('insider_trades'))
    elig = signals.eligible(trades) if not trades.empty else trades
    deals = _display_columns(store.table('deals'))
    if not deals.empty:
        deals['date'] = pd.to_datetime(deals['date'], errors='coerce')
    prices = store.prices()
    sh = with_bse(store.table('shareholding'), store.table('bse_shareholding'))
    elig, sh = with_split_factors(elig, sh, prices)
    store.give_back()
    return Ctx(trades=trades, eligible=elig, deals=deals, securities=store.table('securities'),
               sast=same_day.with_filed(with_bse(store.table('sast'), store.table('bse_sast')), store.table('filed_stakes'), 'stake'),
               actions=with_bse(store.table('actions'), store.table('bse_actions')), meetings=store.table('meetings'),
               shareholding=sh,
               preferential=store.table('preferential'),
               rights=store.table('rights'), prices=prices, ref=signals.as_of(trades), latest=store.latest(),
               marks=_marks(elig), results=store.table('results'), encumbrances=same_day.with_filed(store.table('encumbrances'), store.table('filed_pledges'), 'pledge'), filed=store.table('filed_stakes'))


def need_data(ctx: Ctx) -> bool:
    """Draws the explanation and returns False when there's nothing to show."""
    if ctx.trades.empty:
        from ui import kit
        kit.note('No clean data yet.',
                 'The nightly cleaning step writes clean/current/ in R2; this page fills in after its first run.'
                 if store.configured() else
                 'R2 credentials are not configured for this app (see .streamlit/secrets.toml.example).')
        return False
    return True


PRICE_COLS = ['latest_close', 'low_52w', 'high_52w', 'pct_off_high', 'mcap_bucket']


def with_prices(df: pd.DataFrame, prices: pd.DataFrame) -> pd.DataFrame:
    """Adds the latest close and 52-week range by ISIN (blank where the stock
    has no price in our NSE/BSE files)."""
    if df.empty or prices.empty or 'isin' not in df:
        return df.assign(**{c: None for c in PRICE_COLS})
    p = prices.drop_duplicates('isin').set_index('isin')
    return df.assign(**{c: df['isin'].map(p[c]) if c in p else None for c in PRICE_COLS})


def pre_public_move(df: pd.DataFrame) -> pd.Series:
    """Per filing, the stock's move (%) from the last trade date to the day it
    was made public, on split-adjusted closes (artifacts/price_history.parquet,
    the last ~400 days): what the market had already done before a reader
    could know. Blank where either close is missing."""
    hist = store.price_history()
    out = pd.Series(np.nan, index=df.index)
    if df.empty or not hist:
        return out
    to = pd.to_datetime(df['trade_date_to'], errors='coerce').to_numpy()
    seen = pd.to_datetime(df['broadcast_date'], errors='coerce').dt.normalize().to_numpy()
    for k, (i, a, b) in enumerate(zip(df['isin'], to, seen)):
        h = hist.get(i)
        if h is None or pd.isna(a) or pd.isna(b) or b < a:
            continue
        d, c = h
        ia, ib = np.searchsorted(d, a, side='right') - 1, np.searchsorted(d, b, side='right') - 1
        if ia >= 0 and ib >= 0 and c[ia] > 0:
            out.iloc[k] = (c[ib] / c[ia] - 1) * 100
    return out


def split_since(df: pd.DataFrame, prices: pd.DataFrame, date_col='trade_date_to', of: str = 'price') -> pd.Series:
    """insiders_clean.slim.split_since (the rule lives there since 17 Dec 2026, for the nightly cards step)."""
    return slim.split_since(df, prices, date_col, of)


def with_split_factors(elig: pd.DataFrame, sh: pd.DataFrame, prices: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """insiders_clean.slim.with_split_factors (there since 17 Dec 2026, so the nightly cards step prepares the same way)."""
    return slim.with_split_factors(elig, sh, prices)


def with_flags(df: pd.DataFrame) -> pd.DataFrame:
    """Adds today's tradability flags by ISIN (NSE surveillance stage, trade for trade, SME, tight band,
    circuit-locked days), drawn as amber badges under the company name. Flags, never a filter."""
    return signals.with_tradability(df, store.table('tradability'))


def _marks(eligible: pd.DataFrame) -> dict:
    """ISIN -> [(day made public, side)] for open-market insider trades."""
    if eligible.empty:
        return {}
    e = eligible.dropna(subset=['isin', 'seen'])
    return {i: list(zip(g['seen'], g['side'])) for i, g in e.groupby('isin', sort=False)}


def with_sparks(df: pd.DataFrame, ctx: Ctx) -> pd.DataFrame:
    """Adds `_spark` (the year's price line, insider trades marked) and
    `_chg_1y` by ISIN."""
    from ui import kit
    if df.empty or 'isin' not in df:
        return df
    hist, marks = store.price_history(), ctx.marks if ctx.marks is not None else _marks(ctx.eligible)
    drawn = [kit.spark(*hist[i], marks.get(i, ())) if isinstance(i, str) and i in hist else (None, None)
             for i in df['isin']]
    return df.assign(_spark=[s for s, _ in drawn], _chg_1y=[c for _, c in drawn])


# ---- Issue rows (preferential, rights, QIP): one builder for every page that lists them ----------
# Moved from screens/capital_raises.py (21 Oct) so the Filings page and Capital raises share it.

ALLOTTEE_LABEL = {'PROMOTER': 'Promoters', 'NON_PROMOTER': 'Non-promoters', 'MIXED': 'Promoters and others'}
LOCK_IN_RECENT_DAYS = 30


def _on_today(price, rows, prices, dates):
    """A filed price put on the basis of today's split- and bonus-adjusted close (audit W9)."""
    return pd.to_numeric(price, errors='coerce') * split_since(rows, prices, dates)


def _amount(rows: pd.DataFrame) -> pd.Series:
    """One meaning for "Amount" on every issue kind (audit W11): what was raised once the
    securities are allotted, the approved size before that; the Stage column says which."""
    empty = pd.Series(index=rows.index, dtype=float)
    raised = pd.to_numeric(rows['amount_raised'], errors='coerce') if 'amount_raised' in rows else empty
    approved = pd.to_numeric(rows['amount_total'], errors='coerce') if 'amount_total' in rows else empty
    return raised.fillna(approved)


def _vs_market(offer, close):
    ok = pd.to_numeric(offer, errors='coerce').gt(0) & pd.to_numeric(close, errors='coerce').gt(0)
    return ((pd.to_numeric(offer, errors='coerce') / pd.to_numeric(close, errors='coerce') - 1) * 100).where(ok)


def _stage_rows(records: pd.DataFrame) -> pd.DataFrame:
    """Allotted or listed records, and approvals no listing record points to."""
    r = records.copy()
    linked = set(r.loc[r['stage'] == 'listing', 'linked_app_id'].dropna())
    approved = r[(r['stage'] == 'in_principle') & ~r['app_id'].isin(linked)].assign(status='Approved in principle')
    return pd.concat([r[r['stage'] == 'listing'].assign(status='Allotted or listed'), approved], ignore_index=True)


def issue_rows(records: pd.DataFrame, prices: pd.DataFrame) -> pd.DataFrame:
    """One row per issue as far as the data shows: an allotted or listed
    record (with its approval's amount, allottee and filed ICDR minimum when
    the two are linked), or an approval no listing record points to."""
    if records is None or records.empty:
        return pd.DataFrame()
    rows = _stage_rows(records)
    rows['nse_symbol'] = rows['symbol']
    rows['to'] = rows['allottee_category'].map(ALLOTTEE_LABEL) if 'allottee_category' in rows else None
    rows['amount'] = _amount(rows)
    for c in ('icdr_min_price', 'icdr_min_ours', 'vs_icdr_min', 'instruments'):
        if c not in rows:
            rows[c] = None
    rows = with_prices(rows, prices)
    rows['price_now_basis'] = _on_today(rows.get('offer_price'), rows, prices, ['allotment_date', 'listing_date', 'board_date', 'posted_on'])
    rows['vs_market'] = _vs_market(rows['price_now_basis'], rows['latest_close'])
    rows['ours_vs_filed'] = _vs_market(rows['icdr_min_ours'], rows['icdr_min_price'])
    return rows.sort_values('posted_on', ascending=False, na_position='last', kind='stable').reset_index(drop=True)


def lock_in_calendar(records: pd.DataFrame, prices: pd.DataFrame, today: pd.Timestamp,
                     lines: pd.DataFrame | None = None) -> pd.DataFrame:
    """Lock-in expiries, earliest first, from a month ago on: the lines the
    company filed where the listing XBRL has them, the rule otherwise
    (promoters 18 months, others 6, from the trading-approval date). `lines`
    is the preferential_lockins table; without it the rule lines are built
    from `records`. A rule line of a mixed allotment has no share count (the
    split is not filed), so no market value."""
    if lines is None or lines.empty:
        if records is None or records.empty or 'lock_in_promoter_until' not in records:
            return pd.DataFrame()
        lines = issue_clean.lock_in_lines(records, {})
    rows = lines[lines['expires'].notna()].copy()
    if rows.empty:
        return pd.DataFrame()
    rows['expires'] = pd.to_datetime(rows['expires'])
    rows = rows[rows['expires'] >= today.normalize() - pd.Timedelta(days=LOCK_IN_RECENT_DAYS)].copy()
    rows['nse_symbol'] = rows['symbol']
    rows['days_left'] = (rows['expires'] - today.normalize()).dt.days
    months = rows['months'].map(lambda m: f'{m:g} months' if pd.notna(m) else '')
    rows['what'] = [f'{m}, as filed' if b == 'filed' else f'{w}, {m} (rule)'
                    for b, w, m in zip(rows['basis'], rows['who'], months)]
    rows['note'] = ['Mixed allotment: promoter and other split not filed' if b == 'rule' and pd.isna(s) else ''
                    for b, s in zip(rows['basis'], rows['shares'])]
    rows = with_prices(rows, prices)
    # Shares restated for any split or bonus since trading approval, so the value is at today's price (audit W10).
    shares_now = pd.to_numeric(rows['shares'], errors='coerce') / split_since(rows, prices, ['trading_approval_date', 'allotment_date'], of='shares')
    rows['shares_now'] = shares_now      # the share of the company is of today's count, so of these
    rows['at_market'] = shares_now * pd.to_numeric(rows['latest_close'], errors='coerce')
    return rows.sort_values('expires').reset_index(drop=True)


def rights_rows(records: pd.DataFrame, prices: pd.DataFrame) -> pd.DataFrame:
    """Rights issues: the listing record (ratio, price, dates) or an approval no listing record points to."""
    if records is None or records.empty:
        return pd.DataFrame()
    rows = _stage_rows(records)
    rows['nse_symbol'] = rows['symbol']
    rows['amount'] = _amount(rows)
    rows = with_prices(rows, prices)
    rows['price_now_basis'] = _on_today(rows.get('offer_price'), rows, prices, ['record_date', 'allotment_date', 'posted_on'])
    rows['vs_market'] = _vs_market(rows['price_now_basis'], rows['latest_close'])
    return rows.sort_values('posted_on', ascending=False, na_position='last', kind='stable').reset_index(drop=True)


def qip_rows(records: pd.DataFrame, prices: pd.DataFrame) -> pd.DataFrame:
    """QIPs: the allotment (issue and floor price, discount, allottees) or an
    approval no allotment points to."""
    if records is None or records.empty:
        return pd.DataFrame()
    rows = _stage_rows(records)
    rows['nse_symbol'] = rows['symbol']
    rows['amount'] = _amount(rows)
    rows = with_prices(rows, prices)
    rows['price_now_basis'] = _on_today(rows['issue_price'], rows, prices, ['allotment_date', 'relevant_date', 'posted_on'])
    rows['vs_market'] = _vs_market(rows['price_now_basis'], rows['latest_close'])
    return rows.sort_values('posted_on', ascending=False, na_position='last', kind='stable').reset_index(drop=True)


# ---- Insider filing facts in words: shared by the Filings page and the pages it replaces ----------

# The cleaner's reasons for holding a row back (`flags`) or marking it (`marks`), in words
# (insiders_clean/insider.py and deals.py name them).
FLAG_WORDS = {
    'unmatched_security': 'company not found in the NSE/BSE lists', 'mode_not_filed': 'the filing left the mode of acquisition blank', 'unrecognised_mode': 'mode of acquisition not stated',
    'value_over_25pct_of_mcap': "value over 25% of the company's market cap",
    'holding_jump_on_market_trade': 'holding multiplied 20x or more on a market trade',
    'holding_change_differs_from_quantity': "holding change doesn't match the shares traded",
    'holding_moves_against_side': 'holding moves against the side (a buy that lowers it)',
    'missing_or_zero_value': 'market trade with no value', 'missing_quantity': 'market trade with no shares filed',
    'mode_contradicts_side': 'mode says buy, type says sell (or the reverse)', 'dates_out_of_order': 'dates out of order',
    'disclosed_before_trade': 'disclosed before the trade ended', 'trade_date_in_future': 'trade date in the future',
    'disclosure_dated_in_future': 'disclosure dated in the future',
    'value_off_by_power_of_ten': 'value off by a power of ten (lakh, crore)', 'quantity_value_swapped': 'shares and value swapped',
    'value_filed_as_price_per_share': 'value filed as the price per share', 'valued_at_face_value': 'valued at face value',
    'price_far_outside_day_range': "price far outside the day's range",
    'price_outside_day_range': "price a little outside the day's range",
    'value_repaired': "value put right from the day's prices (the filed value is kept)",
    'route_from_depository': "filed as a market trade; the depositories' record of the same shares says otherwise",
    'open_offer_shares': 'shares tendered in an open offer, filed as a market purchase',
    'holding_multiplied': "a small holder's first large trade: price inside the day's range, holdings add up",
    'government_offer_for_sale': "the Government's stake sale, read as an offer for sale: not counted as insider selling",
    'value_at_face_value_left_out': 'filed at face value, so the value is left out',
    'missing_price_or_quantity': 'no price or no shares', 'missing_side': 'no side', 'date_in_future': 'deal dated in the future',
}


def flag_words(text) -> list[str]:
    """'a,b' (a `flags` or `marks` cell) -> the reasons in words."""
    return [FLAG_WORDS.get(f, f.replace('_', ' ')) for f in str(text or '').split(',')
            if f.strip() and f not in ('nan', '<NA>', 'None')]


def late_text(r) -> str:
    """'Filed late by 3 trading days (insider to company)', or ''."""
    parts = []
    for col, step in (('insider_to_company_sessions', 'insider to company'),
                      ('company_to_exchange_sessions', 'company to exchange')):
        n = pd.to_numeric(r.get(col), errors='coerce')
        if pd.notna(n) and n > DISCLOSURE_LIMIT_SESSIONS:
            x = int(n - DISCLOSURE_LIMIT_SESSIONS)
            parts.append(f'Filed late by {x} trading day{"s" if x != 1 else ""} ({step})')
    return '; '.join(parts)


def window_text(r) -> str:
    """'2 sessions after the trading window reopened (results 15 Oct)' for a marked buy, or ''."""
    from ui import kit
    v = r.get('window_open_buy')
    if not (pd.notna(v) and bool(v)):
        return ''
    n = int(r['sessions_since_window_open'])
    when = 'First session' if n == 0 else f'{n} session{"s" if n != 1 else ""}'
    return f'{when} after the trading window reopened (results {kit.day(r.get("results_date"), with_year=False)})'
