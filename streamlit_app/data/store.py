"""Reads the clean tables. In production from R2 (clean/current/*.parquet,
written nightly by scripts/clean_writer.py and the NSE events collector);
for local work from a folder named by INSIDERS_LOCAL_DATA that has the same
layout (clean/current/..., clean/latest.json)."""
from __future__ import annotations

import io
import json
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import streamlit as st
from lib import r2_data

# Arrow's bundled allocator (jemalloc on Linux, mimalloc on Windows) keeps the memory a parquet was decoded
# into after the frame is built; the system allocator hands it back. Reading four of the site's tables
# left the process at 283 MB with the bundled one and 128 MB with this (22 Oct). Nothing read changes.
pa.set_memory_pool(pa.system_memory_pool())


def _libc():
    """The C library, told to keep two memory areas at most: with one per visitor's thread, what a page freed stayed with
    the thread that freed it, and the site went over its host's limit (28 Dec 2026). None where there is no glibc."""
    try:
        import ctypes
        lib = ctypes.CDLL('libc.so.6')
        lib.mallopt(-8, 2)   # M_ARENA_MAX
        lib.malloc_trim
        return lib
    except (OSError, AttributeError):
        return None


_LIBC = _libc()
_TRIMMED = [0.0]


def give_back(every: float = 0) -> None:
    """Hand freed memory back to the system; nothing when it was done less than `every` seconds ago."""
    if _LIBC is not None and time.monotonic() - _TRIMMED[0] >= every:
        _TRIMMED[0] = time.monotonic()
        _LIBC.malloc_trim(0)

TABLES = ('insider_trades', 'deals', 'securities', 'sast', 'actions', 'meetings', 'shareholding', 'preferential', 'rights', 'tradability',
          'buybacks', 'bse_sast', 'bse_actions', 'bse_shareholding')
TABLES += ('preferential_allottees', 'preferential_lockins', 'qip', 'qip_allottees')   # insiders_clean/issues.py
TABLES += ('promoter_group',)   # members of each promoter group, from the shareholding XBRL
TABLES += ('public_holders',)   # public shareholders over 1%, from the same XBRL (insiders_clean/public_holders.py)
# Tables read as one with another of the same columns, written by a different collector: BSE-only companies' public
# holders over 1% (collectors/bse/events.py, 11 Dec 2026) are read with NSE's. Stacked, nothing else: the BSE table
# holds only companies NSE's shareholding table does not, so no company is in both.
# Results filed with BSE only, or missing from NSE's list (collectors/bse/results.py, 27 Dec 2026): NSE's columns, and no period
# and basis NSE's table holds for the same company.
WITH = {'public_holders': ('bse_public_holders',), 'results': ('bse_results',), 'encumbrances': ('bse_encumbrances',)}   # and pledges filed with BSE alone (collectors/bse/offers.py)
TABLES += ('results',)   # NSE and BSE results from the XBRL (insiders_clean/results.py): the last full year behind a card's size
TABLES += ('encumbrances',)   # SAST Reg 31 (collectors/nse_events): the lender on a promoter's pledge row
TABLES += ('bse_results_filed',)   # results filed with BSE, listed from its announcements, PDFs not read (collectors/bse/announcements.py)
TABLES += ('bse_reg31',)   # SAST Reg 31 filings on BSE, listed from its announcements, PDFs not read (collectors/bse/announcements.py)
TABLES += ('universe',)   # companies of Rs 100 Cr and up (insiders_clean/universe.py): every other table is cut to it
TABLES += ('mf_stock_month', 'mf_changes', 'mf_coverage', 'mf_unread')   # fund houses' month-end portfolios (scripts/mf_portfolios.py)
TABLES += ('mf_entries_exits',)   # a house's first buy of a company since our data starts, and its exits, last 6 month-ends (mf_holdings.entries_exits)
# ...scheme by scheme: per scheme-month totals, the slim moves (active schemes, rows that moved, 12 months; the full
# clean/current/mf_scheme_changes.parquet, every scheme and row, is too large for the site's memory) and the count check
TABLES += ('mf_scheme_month', 'mf_scheme_moves', 'mf_scheme_coverage')
TABLES += ('announcement_reads', 'announcement_reads_history')   # filings read by scripts/announcement_reader.py, values checked; the history is reads older than 60 days
TABLES += ('market_flows',)   # FPI, DII and mutual fund flows a day (scripts/market_flows.py): the flows line, screens/market_flows.py
TABLES += ('industry',)   # four-level industry per ISIN, NSE else BSE else VR export (scripts/industry.py): industry_of, with_industry
TABLES += ('depository_trades',)   # owners' trades as the depositories reported them: a sale no filing and no large deal shows (insiders_clean/owners_now.py)
TABLES += ('coming_offers',)   # buybacks announced and not yet run, and QIPs open now, read from the filings (scripts/coming_offers.py): Offers, Warnings
TABLES += ('takeover_offers',)   # takeover offers from the day they are announced, NSE and BSE, read from the filings (scripts/takeover_offers.py): Offers, Dates, the company page
TABLES += ('holder_offers',)   # rights issues while they run and offers to leave the exchange, both exchanges, read from the filings (scripts/holder_offers.py): Offers, Dates, the company page
TABLES += ('coming_actions', 'bse_coming_actions')   # dividends, splits and record dates announced and still ahead
TABLES += ('cross_check',)   # places where two of our own tables disagree, found every evening (insiders_clean/cross_check.py): one line on the About page
TABLES += ('filed_check',)   # those readings beside the exchanges' own data (insiders_clean/filed_check.py): the About page
TABLES += ('filed_stakes', 'filed_pledges')   # owners' trades and pledges read from the document the day it was filed (scripts/same_day_filings.py): joined in screens/ctx.py
TABLES += ('fpi_sector_flows',)   # NSDL's fortnightly FPI net by sector (scripts/market_flows.py): the Dashboard


def _local() -> Path | None:
    """INSIDERS_LOCAL_DATA, or `streamlit run app.py -- --local-data PATH`."""
    p = os.environ.get('INSIDERS_LOCAL_DATA')
    if not p and '--local-data' in sys.argv[:-1]:
        p = sys.argv[sys.argv.index('--local-data') + 1]
    return Path(p) if p else None


def _read(key: str) -> bytes | None:
    local = _local()
    if local is not None:
        f = local / key
        return f.read_bytes() if f.exists() else None
    if not r2_data.r2_configured():
        return None
    with _LOCK:
        for k in [k for k, v in _FETCHED.items() if time.monotonic() - v[2] > FETCHED_TTL]:
            _FETCHED.pop(k)
        hit = _FETCHED.pop(key, None)
        if hit is not None and hit[1] > 1:
            _FETCHED[key] = [hit[0], hit[1] - 1, hit[2]]
    if hit is not None and time.monotonic() - hit[2] <= FETCHED_TTL:
        return hit[0]
    return r2_data._get_bytes(r2_data.get_client(), key)


# The objects a first visit reads, fetched from R2 side by side instead of one after another: each GET
# is about 0.4 s from the site, and a cold Today read 17 of them in turn (6.6 of its 15 s, 22 Oct). The
# bytes wait here until a reader parses them (once; twice for securities, which the model basket also
# reads whole), then are dropped; leftovers go at the next prefetch or after FETCHED_TTL.
PREFETCH = tuple(f'clean/current/{t}.parquet' for t in (
    'universe', 'insider_trades', 'deals', 'securities', 'sast', 'bse_sast', 'actions', 'bse_actions', 'meetings',
    'shareholding', 'bse_shareholding', 'preferential', 'rights', 'results', 'buybacks', 'tradability', 'qip', 'promoter_group',
    'public_holders', 'bse_public_holders', 'bse_results', 'bse_encumbrances', 'preferential_lockins', 'preferential_allottees', 'qip_allottees', 'encumbrances', 'filed_stakes', 'filed_pledges', 'coming_actions', 'bse_coming_actions')) + tuple(f'artifacts/{a}' for a in (
        'prices_summary_slim.parquet', 'price_history.parquet', 'track_summary.parquet',
        'track_events.parquet', 'forward_outcomes.parquet', 'basket_positions.parquet', 'basket_nav.parquet')) + (
    'clean/latest.json',)
READS = {'clean/current/securities.parquet': 2}
FETCHED_TTL = 300
_FETCHED: dict[str, list] = {}   # key -> [bytes, reads left, fetched at]
_LOCK = threading.Lock()


# A table is read again when its file changed, not every ten minutes (28 Dec 2026): each read held the old and the new copy
# of every table at once. One request lists the files with their tags; when it fails, the tags of the last one stand.
_TAGS: dict[str, str] = {}


@st.cache_data(ttl=180, show_spinner=False)
def _tags() -> dict:
    """{key: tag} of the files under clean/current/ and artifacts/. For a local folder, each file's time."""
    local = _local()
    if local is not None:
        return {f.relative_to(local).as_posix(): str(f.stat().st_mtime_ns)
                for d in ('clean', 'clean/current', 'artifacts') for f in (local / d).glob('*') if f.is_file()}
    if not r2_data.r2_configured():
        return {}
    try:
        client, got = r2_data.get_client(), {}
        for prefix in ('clean/', 'clean/current/', 'artifacts/'):
            for page in client.get_paginator('list_objects_v2').paginate(Bucket=r2_data._bucket(), Prefix=prefix, Delimiter='/'):
                got.update({o['Key']: o['ETag'] for o in page.get('Contents', [])})
        with _LOCK:   # bytes fetched ahead of a file that has changed since are not the file any more
            for k in [k for k in _FETCHED if k in _TAGS and got.get(k) != _TAGS[k]]:
                _FETCHED.pop(k)
        _TAGS.clear()
        _TAGS.update(got)
        return got
    except Exception:  # noqa: BLE001 -- the tables in hand stay; the reader of a missing one reports its error
        return dict(_TAGS)


def version(keys) -> str:
    """Changes when any of these files does. Without a list of files, every ten minutes, as before."""
    tags = _tags()
    return '|'.join(str(tags.get(k)) for k in keys) if tags else f'at {int(time.time() // 600)}'


@st.cache_resource(show_spinner=False)
def _held() -> dict:
    """name -> (version, what was read, good until): one copy of each, the old one dropped before the new one is read."""
    return {}


_READING = threading.RLock()


def _keep(name: str, keys, make, full=lambda new: new is not None and len(new)):
    held, want = _held(), version(keys)
    got = held.get(name)
    if got is not None and got[0] == want and time.monotonic() < got[2]:
        return got[1]
    with _READING:   # one reader at a time: two visitors never build the same table twice
        got = held.get(name)
        if got is not None and got[0] == want and time.monotonic() < got[2]:
            return got[1]
        held.pop(name, None)
        del got
        new = make()
        # Nothing read may be a read that failed: tried again in ten minutes, whatever the file's tag.
        held[name] = (want, new, float('inf') if full(new) else time.monotonic() + 600)
        return new


def _files(name: str) -> tuple:
    """The files one table is made from: its own, those read with it, and the list of companies it is cut to."""
    return tuple(f'clean/current/{t}.parquet' for t in (name, *WITH.get(name, ()), 'universe'))


def prefetch(keys=PREFETCH, workers: int = 30) -> int:
    """Fetch `keys` from R2 in parallel into the read-once buffer `_read` takes them from. A key that fails
    is left out (its reader fetches it again and reports the error as before). Returns how many arrived.
    Nothing to do for a local folder."""
    if _local() is not None or not r2_data.r2_configured():
        return 0
    client = r2_data.get_client()

    def get(key):
        try:
            return key, r2_data._get_bytes(client, key)
        except Exception:  # noqa: BLE001 -- the reader fetches it again and shows the error
            return key, None

    with ThreadPoolExecutor(max_workers=workers) as pool:
        got = [(k, b) for k, b in pool.map(get, keys) if b is not None]
    now = time.monotonic()
    with _LOCK:
        _FETCHED.clear()
        _FETCHED.update({k: [b, READS.get(k, 1), now] for k, b in got})
    return len(got)


def configured() -> bool:
    return _local() is not None or r2_data.r2_configured()


# Kept in R2 for the clean layer and audits; no page reads them, and as Python strings they were a large
# share of the site's memory (meetings' raw_json alone 22 MB of 35): scripts/site_memory_report.py.
UNUSED = ('raw_json', 'xbrl_json', 'xbrl_url', 'xbrl_sha256')
# ...except the filing's XBRL link on the issue tables (a few thousand rows): the Filings page links each issue to it.
LINKS = {('preferential', 'xbrl_url'), ('rights', 'xbrl_url'), ('qip', 'xbrl_url')}
ONLY = {'results': ('isin', 'period_end', 'consolidated', 'ytd_revenue', 'ytd_total_income', 'ytd_profit', 'broadcast_at',
                    'quarter_revenue', 'quarter_profit', 'quarter_profit_owners', 'ytd_start', 'superseded', 'ytd_disagrees',
                    'quarter_eps_basic', 'ytd_worked_out', 'ytd_revenue_filed', 'ytd_profit_filed', 'later_not_used', 'replacement_doubt', 'period_end_filed',   # 28 Dec 2026
                    'symbol', 'company', 'quarter_derived', 'revenue_basis'),   # the Company timeline's quarter line (audit 22 Oct); Results page names, derived mark (13 Nov), revenue line (20 Nov)
        # the Stakes page nets pledges per company and day and shows % of the company, encumbered after and the filing (13 Nov)
        'encumbrances': ('isin', 'symbol', 'company', 'event_type', 'encumbrance_type', 'lender', 'shares', 'pct_of_company', 'event_from', 'encumbered_shares', 'listed_on',
                         'post_event_holding_pct', 'promoter_id', 'broadcast_date', 'attachment', 'from_scan'),
        'depository_trades': ('isin', 'is_promoter', 'side', 'route', 'trade_date', 'pct_of_company'),
        'promoter_group': ('isin', 'symbol', 'quarter_end', 'member_name', 'sub_category', 'shares', 'pct_of_company',
                           'pledged_shares'),   # the company page's card; the whole table was 76 MB in memory
        # the largest table the site holds (232,000 rows): four columns no page reads are left out (28 Dec 2026)
        'mf_changes': ('amc', 'month', 'isin', 'name', 'shares', 'active_shares', 'shares_gross', 'shares_before', 'active_before',
                       'change', 'active_change', 'kind', 'house_kind'),
        # the company page's "Who holds over 1%?" and a holder's companies on the person / fund page
        'public_holders': ('isin', 'symbol', 'quarter_end', 'type', 'holder_name', 'holder_key', 'shares',
                           'pct_of_company')}

# Rows pages never read: the company page shows each company's promoter group at its latest quarter only
# (screens/company.py), so older quarters are not kept. A company whose quarters are all blank keeps its
# rows, so the page reads exactly what it read before.
LATEST = {'promoter_group': ('symbol', 'quarter_end'), 'public_holders': ('symbol', 'quarter_end')}
# ...and for public holders the quarter before it too: the change since the last quarter is the point of the list.
LATEST_N = {'public_holders': 2}

FRESH = ('announcement_reads',)   # rewritten through the day as filings are read: kept for 3 minutes, not 10


def table(name: str) -> pd.DataFrame:
    return _fresh_table(name) if name in FRESH else _table(name)


def universe_isins() -> frozenset | None:
    """ISINs of companies of Rs 100 Cr and up (clean/current/universe.parquet,
    written by the clean step from insiders_clean/universe.py); None until it exists."""
    return _keep('universe isins', ('clean/current/universe.parquet',), _in_universe)


def _in_universe() -> frozenset | None:
    u = _parquet('universe', cut=False)
    return frozenset(u.loc[u['in_universe'].astype(bool), 'isin'].dropna()) if not u.empty and 'in_universe' in u else None


@st.cache_data(ttl=600, show_spinner=False)
def names() -> pd.DataFrame:
    """ISIN, display name and NSE symbol of every security, not cut to the universe: only for the model
    basket, a fixed-rule paper portfolio whose rows must add up to its return even when a holding has
    since fallen under Rs 100 Cr."""
    df = _parquet('securities', cut=False)
    cols = [c for c in ('isin', 'display_name', 'name', 'nse_symbol') if c in df]
    return df[cols].drop_duplicates('isin') if 'isin' in df else pd.DataFrame()


def _parquet(name: str, cut: bool = True) -> pd.DataFrame:
    """A clean table with the columns pages use, cut to the study universe: a
    company under Rs 100 Cr (or a row with no ISIN) never reaches a page, nor
    the site's memory. Tables without an ISIN column are left whole."""
    frames = [f for f in (_columns(name, part) for part in (name, *WITH.get(name, ()))) if f is not None]
    if not frames:
        return pd.DataFrame()
    df = frames[0] if len(frames) == 1 else pd.concat(frames, ignore_index=True)
    uni = universe_isins() if cut and name != 'universe' and 'isin' in df else None
    if uni is not None:     # a share that has left the exchange has no size any more, and its holders can still sell to the buyer (Hitech, Elpro: 2 Jan 2027)
        df = df[df['isin'].isin(uni) | (df['state'].eq('exit') if name == 'holder_offers' else False)].reset_index(drop=True)
    return _latest_only(df, *LATEST[name], n=LATEST_N.get(name, 1)) if name in LATEST else df


def _columns(name: str, part: str) -> pd.DataFrame | None:
    """clean/current/{part}.parquet with the columns pages use of table `name` (None when it is not there)."""
    body = _read(f'clean/current/{part}.parquet')
    if not body:
        return None
    names = [c for c in pq.read_schema(io.BytesIO(body)).names if not c.startswith('__index_level_')]
    keep = [c for c in names if (c not in UNUSED or (name, c) in LINKS) and (name not in ONLY or c in ONLY[name])]
    return pd.read_parquet(io.BytesIO(body), columns=keep)


def _latest_only(df: pd.DataFrame, by: str, when: str, n: int = 1) -> pd.DataFrame:
    """The rows at each `by`'s latest `n` distinct `when`s (`by` compared as the page compares it: as text, in
    capitals)."""
    if df.empty or by not in df or when not in df:
        return df
    key = df[by].astype(str).str.upper()
    try:
        last = df[when].groupby(key).transform('max')
        if n > 1:
            rank = df[[when]].assign(_k=key).drop_duplicates().assign(
                _r=lambda f: f.groupby('_k')[when].rank(method='dense', ascending=False))
            r = df[[when]].assign(_k=key).merge(rank, on=['_k', when], how='left')['_r'].to_numpy()
            return df[(r <= n) | last.isna().to_numpy()]
    except TypeError:   # dates that do not order (text mixed with blanks): kept whole, as before
        return df
    return df[df[when].eq(last) | last.isna()]


# Shared, not copied: st.cache_data keeps a pickled copy of each table and unpickles a fresh one on every
# call (the whole 156k-row promoter_group on each Company page, 22 Oct). Callers never change a table in
# place (screens/ctx.py: pages copy a frame before changing it; tests/test_ui_pages.py checks it).
def _table(name: str) -> pd.DataFrame:
    return _keep(name, _files(name), lambda: _parquet(name))


@st.cache_data(ttl=180, show_spinner=False, max_entries=len(FRESH))
def _fresh_table(name: str) -> pd.DataFrame:
    return _parquet(name)


def prices() -> pd.DataFrame:
    """One row per ISIN: latest close, 52-week high/low (split and bonus
    adjusted), rewritten after each nightly run by scripts/precompute_slim.py."""
    key = 'artifacts/prices_summary_slim.parquet'

    def make():
        body = _read(key)
        return pd.read_parquet(io.BytesIO(body)) if body else pd.DataFrame()
    return _keep(key, (key,), make)


def price_history() -> dict:
    """ISIN -> (dates, closes) for the stocks in our filings, last ~400 days,
    split and bonus adjusted (artifacts/price_history.parquet). Shared by every
    page run, not unpickled per call; the arrays are read-only."""
    key = 'artifacts/price_history.parquet'
    return _keep(key, (key,), _price_lines)


def _price_lines() -> dict:
    body = _read('artifacts/price_history.parquet')
    if not body:
        return {}
    h = pd.read_parquet(io.BytesIO(body))
    h['isin'] = h['isin'].astype('category')   # one string per stock, not per row: was 41 MB of the 49
    h['date'] = pd.to_datetime(h['date'])
    out = {}
    for i, g in h.groupby('isin', sort=False, observed=True):
        d, c = g['date'].to_numpy(), g['close'].to_numpy(dtype='float64')
        d.setflags(write=False)
        c.setflags(write=False)
        out[i] = (d, c)
    return out


@st.cache_data(ttl=1800, show_spinner=False)
def artifact(key: str) -> pd.DataFrame:
    """A parquet the precompute job writes under artifacts/ (empty if absent)."""
    body = _read(key)
    return pd.read_parquet(io.BytesIO(body)) if body else pd.DataFrame()


def _past_file(name: str) -> bytes | None:
    """One file of the ten-year history (insiders_clean/past.py), kept as the compressed bytes and read one company at a time,
    so the site never holds the whole of it as a table."""
    key = f'artifacts/past_{name}.parquet'
    return _keep(key, (key,), lambda: _read(key))


def has_past() -> bool:
    return _past_file('prices') is not None


@st.cache_data(ttl=1800, max_entries=200, show_spinner=False)
def past(name: str, isin: str) -> pd.DataFrame:
    """One company's rows of 'moves', 'years' or 'prices', by its ISIN before or after a split; empty when it has none."""
    if name not in ('moves', 'years', 'prices'):   # the company page asked for 'past_years' and read "no trade in any year" (28 Dec 2026)
        raise KeyError(name)
    body = _past_file(name)
    return pd.read_parquet(io.BytesIO(body), filters=[('line', '==', str(isin)[:9])]) if body else pd.DataFrame()


INDUSTRY_LEVELS = ('macro', 'sector', 'industry', 'basic_industry')


def industry_of(isin, table: pd.DataFrame | None = None) -> dict | None:
    """One company's classification: {macro, sector, industry, basic_industry, source, as_of}, or None when no
    list classifies it. `source` says whose words they are: 'nse', 'bse' (the same four-level scheme),
    'paresh' (the owner's other repository's list: four levels), 'nse_index' (NSE's index lists: macro and sector, with the export's industry in `vr_industry`) or
    'vr_master' (the Value Research export: its own two levels in `sector` and `industry`, macro and basic
    industry empty). A level the source left blank is None, never a guess."""
    t = industry_table() if table is None else table
    if t.empty or not isin:
        return None
    hit = t[t['isin'] == str(isin).strip()]
    if hit.empty:
        return None
    r = hit.iloc[0]
    return {k: (None if pd.isna(r[k]) else r[k]) for k in (*INDUSTRY_LEVELS, 'source', 'as_of')} | {'vr_industry': None if pd.isna(r.get('vr_industry')) else r.get('vr_industry')}


def with_industry(df: pd.DataFrame, on: str = 'isin', table: pd.DataFrame | None = None,
                  levels=INDUSTRY_LEVELS, prefix: str = '') -> pd.DataFrame:
    """`df` with the classification levels (and `industry_source`) joined by ISIN; a copy, row order and count
    kept (one industry row per ISIN). A column `df` already has (e.g. securities' VR `sector`) is not
    overwritten: pass `prefix` ('ind_') to add them beside it."""
    t = industry_table() if table is None else table
    cols = [*levels, 'source']
    names = {c: (f'{prefix}{c}' if c != 'source' else f'{prefix}industry_source') for c in cols}
    out = df.copy()
    if t.empty or on not in out:
        for c in names.values():
            if c not in out:
                out[c] = None
        return out
    right = t[['isin', *cols]].drop_duplicates('isin').rename(columns={'isin': '__isin', **names})
    right = right[[c for c in right.columns if c == '__isin' or c not in out.columns]]
    merged = out.merge(right, how='left', left_on=on, right_on='__isin', validate='many_to_one')
    return merged.drop(columns='__isin').set_axis(out.index)


def industry_table() -> pd.DataFrame:
    """clean/current/industry.parquet (cut to the study universe like every table); empty until the first run."""
    return table('industry')


def snapshot() -> pd.DataFrame:
    """One row per company of the study universe (insiders_clean/snapshot.py, written by the nightly precompute):
    market line, ownership and its change since last quarter, insider flows. Empty until the first run writes it."""
    return artifact('artifacts/company_snapshot.parquet')


@st.cache_data(ttl=600, show_spinner=False, max_entries=500)
def said(isin: str) -> dict:
    """What management said on the company's latest earnings calls (archive/management_said/{ISIN}.json, written by the reader from
    the call transcripts, each fact with its exact quote); {} when none has been read."""
    if not isin or not str(isin).replace('_', '').isalnum():
        return {}
    body = _read(f'archive/management_said/{isin}.json')
    try:
        return json.loads(body) if body else {}
    except ValueError:
        return {}


@st.cache_data(ttl=600, show_spinner=False)
def latest() -> dict:
    body = _read('clean/latest.json')
    return json.loads(body) if body else {}


@st.cache_data(ttl=600, show_spinner=False)
@st.cache_resource(ttl=600, show_spinner=False)
def events_report() -> dict:
    """The last nightly NSE events run (collectors/nse_events/run_daily.publish_report): per stream rows fetched, NSE's
    own results count, the night's notes. Empty before the first run that publishes it."""
    body = _read('reports/nse_events/latest_all.json')
    try:
        return json.loads(body) if body else {}
    except ValueError:
        return {}


@st.cache_data(ttl=600, show_spinner=False)
def price_jumps() -> dict:
    """clean/reports/price_jumps.json (Precompute slim assets, insiders_clean/price_jumps.py): the counts of one-day
    close moves of 40% or more on the price lines, by status. Empty before the first run that writes it."""
    body = _read('clean/reports/price_jumps.json')
    try:
        rep = json.loads(body) if body else {}
    except ValueError:
        return {}
    # The site draws study-universe companies only, so those are the ones a reader can meet on a page.
    top = [r for r in rep.get('rows', []) if r.get('status') in ('made_by_adjustment', 'unexplained') and r.get('in_universe')]
    return {k: v for k, v in rep.items() if k != 'rows'} | {'top': top[:8]}


def report() -> dict:
    info = latest()
    key = info.get('report')
    body = _read(key) if key and key != 'local' else _read('clean/report_local.json')
    return json.loads(body) if body else {}
