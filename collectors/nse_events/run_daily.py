"""Nightly: NSE corporate events for the last 10 days -> archive/ and clean/.

    python -m collectors.nse_events.run_daily [--days 10] [--dataset all|sast|actions|meetings|shareholding|tenders|daily_buybacks|issues]
    python -m collectors.nse_events.run_daily --dataset meetings --from 2025-07-01   # one-off backfill

For each stream it fetches [today - days, today], so filings NSE adds late
are still picked up, and merges into
archive/nse_events/{stream}/year=YYYY.parquet by event_id (re-fetching an
event never adds it twice). The year is the event's own date. Then it
rebuilds clean/current/{stream}.parquet from the whole archive and writes
clean/reports/nse_events/{date}.json.

Shareholding: the listing gives promoter and public % straight away; the
promoter pledge comes from each filing's XBRL, fetched once per filing (at
most MAX_XBRL_PER_RUN a night; the rest wait for the next night). If a
quarter's XBRL can't be parsed, the company's previous quarter's pledge
figures are carried forward with shareholding_stale = true. A company with
no promoter group files no promoter context: promoter 0% as filed
(no_promoter_group), not a failure.

The same download gives the promoter-group member list (TODO item 21): each
filing's members go to a write-once batch under
archive/nse_events/promoter_group/, and clean/current/promoter_group.parquet
is rebuilt from all batches. A filing parsed before member lists existed is
fetched again when it is its company's latest; run with --days 120 and the
workflow's chain=1 to cover every company's latest quarter. The XBRL itself
is kept gzip-compressed in raw_v2/nse/shareholding_xbrl/ (write-once).

Ownership by investor type (parsers.parse_shp_categories: mutual funds,
insurers, FPIs, retail, ...) comes from the same download, into the
CATEGORY_COLS of the shareholding row. A filing in the window without them
is fetched again. `--reparse-raw` (dataset shareholding) makes no NSE call:
it re-reads every XBRL kept in raw_v2/nse/shareholding_xbrl/, fills the
columns on the archive row of that filing, and rebuilds the clean table.
Filings with no raw copy (fetched before 12 Oct 2026) are filled when the
fetch path downloads them again (--days 400 with chain=1 covers four
quarters).

Public shareholders over 1% (parsers.parse_shp_public_holders: the mutual
funds, insurers, FPIs, bodies corporate and individuals each filing names)
are a fourth parse of the same download: every XBRL downloaded goes to a
write-once batch under archive/nse_events/public_holders/, and
clean/current/public_holders.parquet is rebuilt from all batches
(insiders_clean/public_holders.py). `--reparse-raw` reads them from every
kept raw XBRL too, so the quarters already fetched are filled with no NSE
call. The promoter-group members are read again from the same kept XBRLs
(a new write-once batch of the latest parse; the clean table takes the latest per filing).

Buybacks (TODO 12): NSE's tender-offer list (every buyback tender with its
offer price) and the daily buyback reports of open-market buybacks are
collected as streams `tenders` and `daily_buybacks`; with the corporate
actions they make clean/current/buybacks.parquet (insiders_clean/buybacks.py).

Board meetings backfill (TODO 25): `--from DATE` with dataset meetings fetches
past meetings one calendar month per call from DATE, so the results dates of
the whole product year are in (NSE answers past ranges; Feb 2026 held 3,472
rows, the same as its two halves together). Meetings, tenders and daily
buyback reports are stored byte for byte in raw_v2/nse/{stream}/ first
(insiders_clean/raw_store.py) when the run is given a raw store.

Further issues (stream `issues`: preferential, rights and QIP, both stages;
`insiders_clean/issues.py`): every filing NSE posted in the window, one archive
row per filing with NSE's row, and the XBRL of the filings in
issues.XBRL_WANTED parsed once (at most MAX_ISSUE_XBRL_PER_RUN a night, newest
first; pending ones are retried on later nights). List responses and XBRL
files are also stored byte for byte in raw_v2/nse/further_issues/ and
raw_v2/nse/further_issue_xbrl/. The clean tables (preferential, rights, qip
and their allottee and lock-in tables) are written by scripts/clean_writer.py,
which reads this archive. To load history run once with
`--dataset issues --days 550` (an approval up to 180 days older than the first
allotment in the product window still links to it).

A 401/403/429 from NSE stops all further NSE calls for the night; what was
already fetched is still stored.
"""
from __future__ import annotations

import argparse
import threading
from concurrent.futures import ThreadPoolExecutor
import gzip
import json
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'scripts'))

from clean_writer import get, get_blob, list_keys, nse_lists, put, put_parquet, read_parquet
from r2_writer import BUCKET, SECURITY_MASTER_PATH, r2_client

from collectors.nse_events import parsers
from collectors.nse_events.client import Blocked, NSEClient
from insiders_clean import archive, buybacks, issues, ownership, promoter_group, public_holders, raw_store, results, rights_terms, units
from insiders_clean import sast as sast_rules
from insiders_clean.raw_store import RawStore
from insiders_clean.securities import SecurityMaster, bse_list_frame, nse_list_frame

STREAMS = ('sast', 'actions', 'meetings', 'shareholding', 'tenders', 'daily_buybacks')
DATE_COLUMN = {'sast': 'trade_date_to', 'actions': 'ex_date', 'meetings': 'meeting_date',
               'shareholding': 'quarter_end', 'tenders': 'offer_open', 'daily_buybacks': 'report_date'}
# kept byte for byte in raw_v2/ (rule 5). SAST Reg 29 and corporate actions added 13 Nov 2026 (synthesis C13: they had no
# raw copy); the shareholding list is kept by its own hook below (its XBRLs are kept gzipped by fetch_xbrl).
RAW_STREAMS = ('meetings', 'tenders', 'daily_buybacks', 'sast', 'actions')
MAX_XBRL_PER_RUN = 300
IST = timezone(timedelta(hours=5, minutes=30))

ISSUES = 'issues'   # further issues: preferential, rights, QIP
STREAMS = STREAMS + (ISSUES,)
DATE_COLUMN[ISSUES] = 'posted_on'
MAX_ISSUE_XBRL_PER_RUN = 300   # further-issue XBRLs (4-100 KB each) a night
RESULTS = 'results'   # financial results (integrated filing) with their XBRL: insiders_clean/results.py
STREAMS = STREAMS + (RESULTS,)
DATE_COLUMN[RESULTS] = 'broadcast_date'
MAX_RESULTS_XBRL_PER_RUN = 500   # results XBRLs (20-60 KB each) a night; the rest wait for the next night
ENCUMBRANCES = 'encumbrances'   # SAST Reg 31: promoters' pledges / NDUs created, released, invoked, with the lender (22 Oct 2026)
STREAMS = STREAMS + (ENCUMBRANCES,)
DATE_COLUMN[ENCUMBRANCES] = 'broadcast_date'
RAW_STREAMS = RAW_STREAMS + (ENCUMBRANCES,)
RESULTS_PAGE = 100


def prefix(stream):
    return f'archive/nse_events/{stream}/'


def year_of(series: pd.Series) -> pd.Series:
    d = pd.to_datetime(series, errors='coerce')
    return d.dt.year.map(lambda y: f'year={int(y)}' if pd.notna(y) else 'year=unknown')


def merge_into_archive(r2, stream, new: pd.DataFrame, run_date: str) -> tuple[pd.DataFrame | None, int, list]:
    """Merge into year partitions; return (whole archive, added, partitions written)."""
    written, added = [], 0
    if new is not None and not new.empty:
        for part, rows in new.groupby(year_of(new[DATE_COLUMN[stream]])):
            key = f'{prefix(stream)}{part}.parquet'
            merged, n = archive.merge(read_parquet(r2, key), rows, run_date, key='event_id')
            put_parquet(r2, key, merged)
            written.append(part)
            added += n
    keys = sorted(k for k in list_keys(r2, prefix(stream)) if k.endswith('.parquet'))
    frames = [f for f in (read_parquet(r2, k) for k in keys) if f is not None and not f.empty]
    return (pd.concat(frames, ignore_index=True) if frames else None), added, written


def security_master(r2, run_date: str, notes: list, *, max_age_days: int = 10) -> SecurityMaster:
    vr_path = ROOT / SECURITY_MASTER_PATH
    vr = pd.read_csv(vr_path, dtype=str, keep_default_na=False) if vr_path.exists() else None
    mcap_rows, cap_as_of = [], None
    day = date.fromisoformat(run_date)
    if max_age_days < 0:
        raise ValueError('max_age_days must be non-negative')
    for back in range(max_age_days + 1):
        candidate_day = day - timedelta(days=back)
        body = get(r2, f'reference/market_cap/{candidate_day.isoformat()}/data.json')
        if body:
            mcap_rows, cap_as_of = json.loads(body), candidate_day.isoformat()
            break
    master = SecurityMaster(vr_master=vr, nse_list=nse_list_frame(*nse_lists(r2, run_date, notes)),
                            bse_list=bse_list_frame(mcap_rows), market_cap_rows=mcap_rows)
    master.market_cap_as_of = cap_as_of
    return master


def add_identity(df: pd.DataFrame, master: SecurityMaster) -> pd.DataFrame:
    """ISIN and display name from the security master. These tables are keyed by NSE symbol, and the
    symbol's ISIN in today's NSE list is the company's current one: it wins over the filed ISIN, which can be
    retired (Electrosteel INE086A01011 before its split, JSW Dulux INE133A01011 as Akzo Nobel India; audit
    22 Oct) and still be in the 01 Sep master. Only an exact symbol counts; otherwise the filed ISIN stays.
    `isin_filed` keeps what was filed when it differs."""
    df = df.copy()
    own = df['isin'] if 'isin' in df.columns else pd.Series([None] * len(df), index=df.index)
    hits = [master.resolve('nse', s) for s in df['symbol']]
    # a symbol on no list, filed without an ISIN: the company of exactly that name (UMIYA-MRO, "UMIYA BUILDCON LIMITED", listed as MRO-TEK)
    names = df['company'] if 'company' in df.columns else [None] * len(df)
    named = [master.resolve('nse', None, name=n)[0] if how == 'unmatched' and not (isinstance(o, str) and o.strip()) else None
             for (_, how), n, o in zip(hits, names, own)]
    resolved = [i if how == 'symbol' else n for (i, how), n in zip(hits, named)]

    def pick(o, r):
        o = o.strip() if isinstance(o, str) and o.strip() else None
        return r or o

    df['isin'] = [pick(o, r) for o, r in zip(own, resolved)]
    df['isin_filed'] = [o if isinstance(o, str) and o.strip() and o.strip() != i else None for o, i in zip(own, df['isin'])]
    recs = {i: master.record(i) for i in pd.Series(df['isin']).dropna().unique()}
    df['company_display'] = [(recs.get(i) or {}).get('display_name') or c for i, c in zip(df['isin'], df['company'])]
    df['unmatched_security'] = df['isin'].isna()
    return df


def clean_shareholding(arch: pd.DataFrame) -> pd.DataFrame:
    """One row per company and quarter (a revised filing replaces the
    original), with the previous quarter's pledge carried forward when this
    quarter's XBRL couldn't be parsed."""
    df = arch.copy()
    df['submission_date'] = pd.to_datetime(df['submission_date'], errors='coerce')
    df['quarter_end'] = pd.to_datetime(df['quarter_end'], errors='coerce')
    df = (df.sort_values(['symbol', 'quarter_end', 'submission_date'])
            .drop_duplicates(['symbol', 'quarter_end'], keep='last'))
    df['shareholding_stale'] = False
    cols = ['promoter_pledge_pct', 'promoter_encumbered_pct']
    for c in cols:
        if c not in df.columns:
            df[c] = None
        df[c] = pd.to_numeric(df[c], errors='coerce')
    failed = df['xbrl_status'].astype(str).ne('ok') if 'xbrl_status' in df.columns else pd.Series(True, index=df.index)
    for c in cols:
        carried = df.groupby('symbol')[c].ffill()
        df.loc[failed, c] = carried[failed]
    df.loc[failed & df['promoter_pledge_pct'].notna(), 'shareholding_stale'] = True
    # Ownership by investor type: never carried forward; blank until the quarter's own XBRL is read.
    for c in CATEGORY_COLS:
        if c not in df.columns:
            df[c] = None
    for c in CATEGORY_VALUES + XBRL_COLS[2:-1]:   # the archive's years hold some of these as text, some as numbers
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors='coerce')
    if 'no_promoter_group' in df.columns:
        df['no_promoter_group'] = df['no_promoter_group'].astype('string').str.lower().map({'true': True, 'false': False, '1': True, '0': False, '1.0': True, '0.0': False}).astype('boolean')
    for c in CATEGORY_COLS[:3]:
        df[c] = df[c].astype('string')
    return df


def shareholding_coverage(clean: pd.DataFrame) -> dict:
    """How far the shareholding table has got: companies, the quarter each
    company's latest filing is for, how many pledge files are still waiting,
    why files failed, and how many latest filings have their promoter-group
    member list. Counts only; nothing here changes the data."""
    if clean is None or clean.empty:
        return {'companies': 0, 'pending_xbrl': 0, 'pending_latest': 0, 'pending_members': 0, 'pending_categories': 0}
    status = clean['xbrl_status'].astype(str) if 'xbrl_status' in clean.columns else pd.Series('pending', index=clean.index)
    latest = clean.sort_values('quarter_end').groupby('symbol').tail(1)
    lstat = status.loc[latest.index]
    quarters = latest['quarter_end'].dt.strftime('%Y-%m-%d').value_counts().sort_index(ascending=False).head(4)
    col = lambda c: clean[c] if c in clean.columns else pd.Series(None, index=clean.index, dtype=object)  # noqa: E731
    failed = status.str.startswith('failed')
    mstat = col('members_status').astype('string').fillna('not fetched')
    cstat = col('categories_status').astype('string').fillna('not fetched')
    no_group = col('no_promoter_group').astype('boolean').fillna(False)
    return {
        'companies': int(clean['symbol'].nunique()),
        'latest_quarter_of_company': {k: int(v) for k, v in quarters.items()},
        'xbrl_status': {k: int(v) for k, v in status.str.split(':').str[0].value_counts().items()},
        # Why files fail, by exception type (e.g. 'failed: KeyError') and by the parser's reason, so a failure can be
        # read from the run log.
        'xbrl_failure_types': {k: int(v) for k, v in status[failed].value_counts().items()},
        'xbrl_failure_reasons': {str(k): int(v) for k, v in col('xbrl_error')[failed].fillna('(not recorded)').value_counts().items()},
        # Parsed, with promoter shares 0 as filed: the company names no promoter group (ITC, L&T, ICICI Bank).
        'no_promoter_group': int((no_group & status.eq('ok')).sum()),
        'pending_xbrl': int((status == 'pending').sum()),
        'pending_latest': int((lstat == 'pending').sum()),
        'latest_with_pledge': int(latest['promoter_pledge_pct'].notna().sum()),
        # Promoter-group member lists (docs/TODO.md item 21): latest filing of each company.
        'members_status_latest': {str(k): int(v) for k, v in mstat.loc[latest.index].str.split(':').str[0].value_counts().items()},
        'members_check_latest': {str(k): int(v) for k, v in col('members_check').loc[latest.index].dropna().value_counts().items()},
        'pending_members': int(mstat.loc[latest.index].isin(['pending', 'not fetched']).sum()),
        # Ownership by investor type: every quarter, and each company's latest.
        'categories_status': {str(k): int(v) for k, v in cstat.str.split(':').str[0].value_counts().items()},
        'categories_check': {str(k): int(v) for k, v in col('categories_check').dropna().value_counts().items()},
        'categories_unmapped': int(col('categories_unmapped').notna().sum()),
        'categories_latest_ok': int(cstat.loc[latest.index].eq('ok').sum()),
        'pending_categories': int(cstat.eq('pending').sum()),
    }


XBRL_COLS = ('xbrl_status', 'xbrl_error', 'promoter_shares', 'total_shares', 'promoter_pledged_shares',
             'promoter_encumbered_shares', 'promoter_pledge_pct', 'promoter_encumbered_pct', 'no_promoter_group')
MEMBER_COLS = ('members_status', 'promoter_members', 'members_check')
# Ownership by investor type (parsers.parse_shp_categories). promoter_shares is already in XBRL_COLS.
CATEGORY_VALUES = tuple(f'{b}_{k}' for b in parsers.SHP_CATEGORIES for k in ('shares', 'pct')
                        if f'{b}_{k}' != 'promoter_shares') + ('dr_shares', 'pct_base_shares')
CATEGORY_COLS = ('categories_status', 'categories_check', 'categories_unmapped') + CATEGORY_VALUES
SHP_RAW_FETCHES = 'raw_v2/nse/shareholding_xbrl/fetches/'
RESULTS_LIST_FETCHES = 'raw_v2/nse/results_list/fetches/'
RESULTS_XBRL_FETCHES = 'raw_v2/nse/results_xbrl/fetches/'


def _set_categories(frame: pd.DataFrame, i, body: str) -> None:
    """Fill one row's CATEGORY_COLS from an XBRL. A file that can't be parsed
    (no totals: the reason is xbrl_error's) gets only the failed status."""
    try:
        facts = parsers.parse_shp_categories(body)
    except Exception as exc:  # noqa: BLE001
        for c in CATEGORY_COLS[1:]:
            frame.at[i, c] = None
        frame.at[i, 'categories_status'] = f'failed: {type(exc).__name__}'
        return
    for c in CATEGORY_COLS[1:]:
        frame.at[i, c] = facts.get(c)
    frame.at[i, 'categories_status'] = 'ok'


def _latest_per_company(listing: pd.DataFrame) -> set:
    """event_ids of each company's latest filing in the listing (latest quarter, then latest submission)."""
    if listing.empty or 'symbol' not in listing:
        return set()
    order = listing.sort_values([c for c in ('symbol', 'quarter_end', 'submission_date') if c in listing], kind='stable')
    return set(order.drop_duplicates('symbol', keep='last')['event_id'])


def _keep_raw(raw, body: str, row) -> str | None:
    """Store the XBRL in the write-once raw layer, gzip-compressed (about 30x
    smaller; gzip with no timestamp, so the same file is the same blob).
    Returns the SHA-256 of the bytes NSE sent. Best effort: a storage error
    never stops the parse."""
    data = body.encode('utf-8')
    sha = raw_store.sha256_hex(data)
    if raw is not None:
        try:
            raw.put('nse', 'shareholding_xbrl', gzip.compress(data, 9, mtime=0), url=row['xbrl_url'],
                    params={'record_id': row.get('record_id'), 'symbol': row.get('symbol'), 'stored_as': 'gzip',
                            'sha256_as_sent': sha}, content_type='application/gzip',
                    covers={'quarter_end': str(row.get('quarter_end'))})
        except Exception:  # noqa: BLE001
            pass
    return sha


def fetch_xbrl(nse: NSEClient, listing: pd.DataFrame, known: pd.DataFrame | None, report: dict,
               max_xbrl: int = MAX_XBRL_PER_RUN, members: list | None = None, raw=None,
               run_date: str | None = None, holders: list | None = None) -> pd.DataFrame:
    """Add pledge figures to listing rows whose XBRL hasn't been parsed yet,
    and the promoter-group member list (parsers.parse_shp_members) from the
    same download. A filing parsed before member lists existed is fetched
    again only when it is its company's latest in the listing, so a catch-up
    covers the latest quarter of every company. Parsed members are appended
    to `members` (one frame per filing); one download counts once against
    max_xbrl. The ownership by investor type (CATEGORY_COLS) is read from the
    same download; a filing without it (parsed before it existed) is fetched
    again whenever it is in the listing, newest quarters first. The public
    holders over 1% of every file downloaded are appended to `holders`
    (parsers.parse_shp_public_holders; a filing that names none adds an empty
    frame)."""
    done, mdone, cdone, prev = set(), set(), set(), None
    if known is not None and 'xbrl_status' in known.columns:
        done = set(known.loc[known['xbrl_status'].astype(str).eq('ok'), 'event_id'])
        if 'members_status' in known.columns:
            mdone = set(known.loc[known['members_status'].astype(str).eq('ok'), 'event_id'])
        if 'categories_status' in known.columns:
            cdone = set(known.loc[known['categories_status'].astype(str).eq('ok'), 'event_id'])
        prev = known.set_index('event_id')
    if known is not None and 'xbrl_status' in known.columns and 'event_id' in listing:
        # filings still pending in the archive that NSE's list no longer goes back to (28 Dec 2026: 2,349, most of Sep 2025; the
        # catch-up read the same 13 files every round): their links are in the archive
        old = known[known['xbrl_status'].astype('string').eq('pending').fillna(False) & known['xbrl_url'].notna()
                    & ~known['event_id'].isin(set(listing['event_id']))]
        report['xbrl_from_archive'] = len(old)
        if len(old):
            listing = pd.concat([listing, old[[c for c in listing.columns if c in old.columns]]], ignore_index=True)
    latest = _latest_per_company(listing)
    listing = listing.copy()
    listing['xbrl_url'] = listing['xbrl_url'].where(~listing['xbrl_url'].astype('string').str.endswith('/-').fillna(False), None)   # no file: NSE prints "-"
    for c in XBRL_COLS + MEMBER_COLS + CATEGORY_COLS:
        listing[c] = None
    fetched, blocked = 0, False
    # Newest quarters first: the latest filing per company is what the pages show.
    for i, row in listing.sort_values('quarter_end', ascending=False, kind='stable', key=lambda s: pd.to_datetime(s, errors='coerce')).iterrows():
        eid = row['event_id']
        totals_done = eid in done
        if prev is not None and eid in prev.index:
            for c in XBRL_COLS + MEMBER_COLS + CATEGORY_COLS:
                if c in prev.columns and (totals_done or c not in XBRL_COLS):
                    listing.at[i, c] = prev.at[eid, c]
        need_members = eid not in mdone and (not totals_done or eid in latest)
        need_categories = eid not in cdone
        if totals_done and not need_members and not need_categories:
            continue

        def mark(status):   # what wasn't read from this filing tonight
            if not totals_done:
                listing.at[i, 'xbrl_status'] = status
            if need_members:
                listing.at[i, 'members_status'] = status
            if need_categories:
                listing.at[i, 'categories_status'] = status

        if blocked or fetched >= max_xbrl or not row.get('xbrl_url'):
            mark('pending' if row.get('xbrl_url') else 'no_xbrl')
            continue
        fetched += 1
        try:
            body = nse.xbrl(row['xbrl_url'])
        except Blocked:
            # Keep what was parsed tonight; the rest wait for the next run.
            mark('pending')
            blocked = True
            report['xbrl_blocked'] = True
            report['notes'].append('NSE refused an XBRL download; remaining XBRLs wait for the next run')
            continue
        except Exception as exc:  # noqa: BLE001 -- one bad file must not stop the rest
            mark(f'failed: {type(exc).__name__}')
            if not totals_done:
                listing.at[i, 'xbrl_error'] = str(exc)[:120]
            continue
        sha = _keep_raw(raw, body, row)
        if holders is not None:
            _add_holders(holders, body, row.to_dict(), sha, run_date or '', report)
        if need_categories:
            _set_categories(listing, i, body)
        if not totals_done:
            try:
                facts = parsers.parse_shp_xbrl(body)
                for k, v in facts.items():
                    if k in listing.columns:
                        listing.at[i, k] = v
                listing.at[i, 'xbrl_status'] = 'ok'
                listing.at[i, 'xbrl_error'] = None
            except Exception as exc:  # noqa: BLE001
                listing.at[i, 'xbrl_status'] = f'failed: {type(exc).__name__}'
                listing.at[i, 'xbrl_error'] = str(exc)[:120]
        if not need_members:   # fetched again for the investor types only; the member list is already in
            continue
        try:
            found, check = parsers.parse_shp_members(body)
            listing.at[i, 'members_status'] = 'ok'
            listing.at[i, 'promoter_members'] = check['members']
            listing.at[i, 'members_check'] = check['check']
            if members is not None:
                members.append(promoter_group.member_rows(found, row.to_dict(), check['check'], sha,
                                                          run_date or ''))
        except Exception as exc:  # noqa: BLE001
            listing.at[i, 'members_status'] = f'failed: {type(exc).__name__}'
    report['xbrl_fetched'] = fetched
    return listing


def _add_holders(holders: list, body: str, filing: dict, sha, run_date: str, report: dict) -> None:
    """The public holders over 1% of one XBRL, as rows with the filing's identity, appended to `holders`; the parse
    check counted in report['public_holders_parse'] (ok / unmapped / over_category / failed), never fatal."""
    counts = report.setdefault('public_holders_parse', {})
    try:
        found, check = parsers.parse_shp_public_holders(body)
    except Exception as exc:  # noqa: BLE001
        key = f'failed: {type(exc).__name__}'
        counts[key] = counts.get(key, 0) + 1
        return
    counts[check['check']] = counts.get(check['check'], 0) + 1
    for section, n in check['unmapped'].items():   # a section with names this parser does not read: said, not guessed
        u = report.setdefault('public_holders_unmapped', {})
        u[section] = u.get(section, 0) + n
    holders.append(public_holders.holder_rows(found, filing, check['check'], sha, run_date))


def _add_members(members: list, body: str, filing: dict, sha, run_date: str, report: dict) -> None:
    """The promoter-group members of one XBRL, as rows with the filing's identity, appended to `members`; the parse
    check counted in report['members_parse'] (match / mismatch / no_members / failed), never fatal."""
    counts = report.setdefault('members_parse', {})
    try:
        found, check = parsers.parse_shp_members(body)
    except Exception as exc:  # noqa: BLE001
        key = f'failed: {type(exc).__name__}'
        counts[key] = counts.get(key, 0) + 1
        return
    counts[check['check']] = counts.get(check['check'], 0) + 1
    members.append(promoter_group.member_rows(found, filing, check['check'], sha, run_date))


def reparse_shareholding_raw(r2, workers: int = 16, holders: list | None = None, run_date: str = '',
                             members: list | None = None) -> dict:
    """Ownership by investor type for every filing whose XBRL is kept in
    raw_v2/nse/shareholding_xbrl/, with no NSE call: each fetch record names
    the filing (params.record_id) and its blob; the blob is un-gzipped, its
    SHA-256 checked against the record's sha256_as_sent, parsed, and the
    CATEGORY_COLS of the archive row with that record_id are replaced
    (first_seen and last_seen stay as they were; raw is only read). The
    public holders over 1% of each archive row with a raw copy are appended
    to `holders` (the catch-up for quarters fetched before they were parsed), and so are the promoter-group members to
    `members` (28 Nov 2026: rows parsed before the % came from the shares carry the filed %, 100 times too big for
    taxonomy 2025-05-31; a new batch of the latest parse replaces them, TODO 12). Counts for the report."""
    keys = [k for k in list_keys(r2, SHP_RAW_FETCHES) if k.endswith('.json')]
    with ThreadPoolExecutor(workers) as ex:
        records = list(ex.map(lambda k: json.loads(get(r2, k) or b'{}'), keys))
    newest: dict[str, dict] = {}
    for rec in records:
        rid = str((rec.get('params') or {}).get('record_id') or '')
        if rid and rec.get('blob_key') and rec.get('fetched_at_utc', '') >= newest.get(rid, {}).get('fetched_at_utc', ''):
            newest[rid] = rec
    counts = {'fetch_records': len(keys), 'filings_with_raw': len(newest), 'raw_missing': 0, 'raw_hash_mismatch': 0}

    def body_of(rec):
        blob = get_blob(r2, rec['blob_key'])
        if blob is None:
            return 'raw_missing', None
        data = gzip.decompress(blob) if (rec.get('params') or {}).get('stored_as') == 'gzip' else blob
        want = (rec.get('params') or {}).get('sha256_as_sent')
        if want and raw_store.sha256_hex(data) != want:
            return 'raw_hash_mismatch', None
        return 'ok', data.decode('utf-8')

    rids = sorted(newest)
    with ThreadPoolExecutor(workers) as ex:
        bodies = dict(zip(rids, ex.map(lambda r: body_of(newest[r]), rids)))
    parsed = pd.DataFrame(index=rids, columns=list(CATEGORY_COLS), dtype=object)
    for rid, (state, body) in bodies.items():
        if state != 'ok':
            counts[state] += 1
            parsed = parsed.drop(index=rid)
            continue
        _set_categories(parsed, rid, body)
    bodies = {rid: b for rid, (state, b) in bodies.items() if state == 'ok'} if (holders is not None or members is not None) else {}
    counts['parsed'] = {str(k): int(v) for k, v in parsed['categories_status'].astype(str).value_counts().items()}
    counts['check'] = {str(k): int(v) for k, v in parsed['categories_check'].dropna().value_counts().items()}
    filled, rows, rows_filled = set(), 0, 0
    for key in sorted(k for k in list_keys(r2, prefix('shareholding')) if k.endswith('.parquet')):
        part = read_parquet(r2, key)
        if part is None or part.empty or 'record_id' not in part.columns:
            continue
        rows += len(part)
        rid = part['record_id'].astype('string').fillna('')
        hit = rid.isin(parsed.index)
        if not hit.any():
            continue
        part = part.copy()
        for c in CATEGORY_COLS:
            vals = rid[hit].map(parsed[c])
            if c in CATEGORY_VALUES:
                col = pd.to_numeric(part[c], errors='coerce') if c in part.columns else pd.Series(float('nan'), index=part.index)
                col.loc[hit] = pd.to_numeric(vals, errors='coerce')
            else:
                col = part[c].astype('string') if c in part.columns else pd.Series(pd.NA, index=part.index, dtype='string')
                col.loc[hit] = vals.astype('string')
            part[c] = col
        # a filing kept in raw whose totals could not be read then (BSE Ltd's own four quarters, 28 Dec 2026): read again
        again = hit & part['xbrl_status'].astype('string').str.startswith('failed').fillna(False) if 'xbrl_status' in part else hit & False
        for i in part.index[again.astype(bool)]:
            state, body = body_of(newest[str(rid[i])])
            try:
                facts = parsers.parse_shp_xbrl(body) if state == 'ok' else {}
            except ValueError:
                facts = {}
            if facts:
                for c, v in {**facts, 'xbrl_status': 'ok', 'xbrl_error': None}.items():
                    if c in part.columns:
                        part[c] = part[c].astype(object)
                        part.at[i, c] = v
                counts['totals_read_now'] = counts.get('totals_read_now', 0) + 1
        for c in XBRL_COLS[2:-1]:
            if c in part.columns:
                part[c] = pd.to_numeric(part[c], errors='coerce')
        put_parquet(r2, key, part)
        filled |= set(rid[hit])
        rows_filled += int(hit.sum())
        if holders is not None:
            for _, row in part[hit].iterrows():
                rec = newest[str(row['record_id'])]
                _add_holders(holders, bodies[str(row['record_id'])], row.to_dict(),
                             (rec.get('params') or {}).get('sha256_as_sent'), run_date, counts)
        if members is not None:
            for _, row in part[hit].iterrows():
                rec = newest[str(row['record_id'])]
                _add_members(members, bodies[str(row['record_id'])], row.to_dict(),
                             (rec.get('params') or {}).get('sha256_as_sent'), run_date, counts)
    counts.update(archive_rows=rows, archive_rows_filled=rows_filled, archive_rows_without_raw=rows - rows_filled,
                  raw_without_archive_row=len(set(parsed.index) - filled))
    return counts


def month_chunks(start: date, end: date) -> list[tuple[date, date]]:
    """Calendar months covering [start, end], clipped to it."""
    out, cur = [], start
    while cur <= end:
        nxt = date(cur.year + (cur.month == 12), cur.month % 12 + 1, 1)
        out.append((cur, min(nxt - timedelta(days=1), end)))
        cur = nxt
    return out


def raw_hook(raw, stream, covers):
    """on_response for the NSE client: the exact bytes into raw_v2/ before
    anything is parsed. A failed raw write fails the stream (rule 5)."""
    def hook(url, resp):
        raw.put('nse', stream, resp.content, url=url, status=resp.status_code,
                content_type=resp.headers.get('Content-Type'), covers=covers)
    return hook


def fetch_meetings(nse, start: date, today: date, raw=None, backfill_from: date | None = None):
    """(meetings, dropped). Meetings are announced ahead, so the window
    looks 60 days forward; a backfill goes one calendar month per call."""
    end = today + timedelta(days=60)
    spans = month_chunks(backfill_from, end) if backfill_from else [(start, end)]
    frames, dropped = [], 0
    for a, b in spans:
        if raw is not None:
            nse.on_response = raw_hook(raw, 'meetings', {'from': a.isoformat(), 'to': b.isoformat()})
        df, n = parsers.parse_board_meetings(nse.board_meetings(a, b), keep_all=True)
        frames.append(df)
        dropped += n
    full = [f for f in frames if not f.empty]
    df = pd.concat(full, ignore_index=True).drop_duplicates('event_id', keep='last') if full else frames[0]
    return df, dropped


ACTION_INDEXES = ('equities', 'sme')   # NSE main board and SME board


FILED_ACTIONS = ROOT / 'reference_data' / 'filed_actions.json'


def filed_actions() -> pd.DataFrame:
    """Corporate actions NSE's own list leaves out, read from the company's filing on NSE (each row names its document): in
    the list's shape, so the parser reads them like any other. GICL's split and bonus of 15 Oct 2025, an SME name then,
    had read as a 73% fall."""
    return parsers.parse_corporate_actions(json.loads(FILED_ACTIONS.read_text()), keep_all=True)[0]


ACTIONS_AHEAD = 60   # dividends, splits and record dates are listed days before: until 31 Dec 2026 only what had passed was asked for


def fetch_actions(nse, start: date, today: date, raw=None, backfill_from: date | None = None):
    """(actions, dropped). A backfill goes one calendar month per call. Audit 20 Nov 2026: NSE's action archive
    began with the nightly of 28 Sep 2026 (10 days back each run) and was never backfilled, so every split or bonus
    before then came from BSE's history alone, and a company not on BSE at its ex-date had none (E2E's split of
    05 Jun 2026, BSE-listed from 12 Jun; TEMBO 05 Aug 2026, BSE from 15 Oct; SIKKO 27 Nov 2025, NSE only)."""
    spans = month_chunks(backfill_from, today) if backfill_from else [(start, today)]
    frames, dropped = [], 0
    # Audit 21 Nov 2026: only index=equities was asked, so NSE's SME board had no actions at all; all 12 companies
    # behind the study universe's 13 unexplained price jumps are NSE SME names with no BSE code and no action row
    # (VMARCIND -81% 07 Jul 2026, ORIANA and DHARIWAL with a new ISIN, the mark of a split). SME is asked too
    # (ACTION_INDEXES); its rows carry series SM/ST, so their event ids never collide with the main board's.
    for a, b in spans:
        for index in ACTION_INDEXES:
            if raw is not None and backfill_from:
                nse.on_response = raw_hook(raw, 'actions', {'from': a.isoformat(), 'to': b.isoformat(), 'index': index})
            df, n = parsers.parse_corporate_actions(nse.corporate_actions(a, b, index=index), keep_all=True)
            frames.append(df)
            dropped += n
    full = [f for f in frames if not f.empty]
    df = pd.concat(full, ignore_index=True).drop_duplicates('event_id', keep='last') if full else frames[0]
    return df, dropped


def build_buybacks(r2, master, run_date, report) -> None:
    """clean/current/buybacks.parquet from tenders, daily reports and corporate actions."""
    arch = {s: archive.clean_view(merge_into_archive(r2, s, None, run_date)[0])[0]
            for s in ('tenders', 'daily_buybacks', 'actions')}
    if all(a is None or a.empty for a in arch.values()):
        return
    terms = read_parquet(r2, 'archive/bse_events/buyback_terms/all.parquet')   # collectors/bse/offers.py
    bb, rep = buybacks.build(arch['tenders'], arch['daily_buybacks'], arch['actions'], terms)
    report['buybacks'] = rep
    if not bb.empty:
        put_parquet(r2, 'clean/current/buybacks.parquet', add_identity(bb, master))


GZIP_RAW = {'results_xbrl'}   # stored gzip-compressed, as shareholding_xbrl (15 Nov 2026: 4 GB of plain XML, 15x smaller)


def store_raw(raw: RawStore | None, dataset: str, body: str, url: str, report: dict, content_type: str, covers=None):
    """The exact text NSE sent, write-once in raw_v2. Never stops the run: a
    failure is counted in the report. A dataset in GZIP_RAW is stored gzip-compressed (no timestamp, so the same file is
    the same blob), its fetch record naming `stored_as` gzip and the SHA-256 of the bytes as sent."""
    if raw is None:
        return
    try:
        data = body.encode('utf-8')
        if dataset in GZIP_RAW:
            raw.put('nse', dataset, gzip.compress(data, 9, mtime=0), url=url, content_type='application/gzip', covers=covers,
                    params={'stored_as': 'gzip', 'sha256_as_sent': raw_store.sha256_hex(data), 'content_type_as_sent': content_type})
            return
        raw.put('nse', dataset, data, url=url, content_type=content_type, covers=covers)
    except Exception as exc:  # noqa: BLE001
        counts = report.setdefault('raw_not_stored', {})
        counts[type(exc).__name__] = counts.get(type(exc).__name__, 0) + 1


def issue_filings(nse: NSEClient, raw: RawStore | None, start: date, today: date, report: dict) -> pd.DataFrame:
    """Archive rows for every further-issue filing NSE posted in [start, today].
    A refusal stops the lists (Blocked goes up); one failing list does not."""
    frames = []
    for kind in issues.KINDS:
        for stage in ('in_principle', 'listing'):
            url = nse.further_issues_url(kind, stage, start, today)
            try:
                text = nse.get(url, as_json=False)
                store_raw(raw, 'further_issues', text, url, report, 'application/json',
                          {'from': start.isoformat(), 'to': today.isoformat(), 'kind': kind, 'stage': stage})
                j = json.loads(text)
                frames.append(issues.filing_rows(kind, stage, j.get('data', []) if isinstance(j, dict) else j))
            except Blocked:
                raise
            except Exception as exc:  # noqa: BLE001
                report['notes'].append(f'issues/{kind}/{stage}: list failed ({type(exc).__name__}: {exc})')
    frames = [f for f in frames if not f.empty]
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=issues.FILING_COLUMNS)


def fetch_issue_xbrl(nse: NSEClient, raw: RawStore | None, rows: pd.DataFrame, known: pd.DataFrame | None,
                     report: dict, max_xbrl: int = MAX_ISSUE_XBRL_PER_RUN) -> pd.DataFrame:
    """Parsed XBRL facts on tonight's filings, each file fetched once: facts
    already parsed are carried over, and filings still 'pending' in the archive
    (refused or over the cap on an earlier night) are retried even when the
    window no longer lists them. Only issues.XBRL_WANTED are fetched."""
    rows = rows.copy()
    prev = known.set_index('event_id') if known is not None and not known.empty else None
    if prev is not None:
        pending = known[known['xbrl_status'].astype('string').eq('pending').fillna(False)
                        & ~known['event_id'].isin(rows['event_id'])]
        rows = pd.concat([rows, pending[[c for c in issues.FILING_COLUMNS if c in pending.columns]]], ignore_index=True)
    rows['xbrl_status'] = rows['xbrl_status'].astype(object)
    rows['xbrl_json'] = rows['xbrl_json'].astype(object)
    fetched, blocked = 0, False
    for i, row in rows.sort_values('posted_on', ascending=False, kind='stable', na_position='last').iterrows():
        eid = row['event_id']
        if prev is not None and eid in prev.index and str(prev.at[eid, 'xbrl_status']) == 'ok':
            rows.at[i, 'xbrl_status'], rows.at[i, 'xbrl_json'] = 'ok', prev.at[eid, 'xbrl_json']
            continue
        if (row['kind'], row['stage']) not in issues.XBRL_WANTED:
            rows.at[i, 'xbrl_status'] = 'not_needed'
            continue
        url = row['xbrl_url']
        if not isinstance(url, str) or not url.startswith('http'):
            rows.at[i, 'xbrl_status'] = 'no_xbrl'
            continue
        if blocked or fetched >= max_xbrl:
            rows.at[i, 'xbrl_status'] = 'pending'
            continue
        fetched += 1
        try:
            text = nse.xbrl(url)
            store_raw(raw, 'further_issue_xbrl', text, url, report, 'application/xml')
            rows.at[i, 'xbrl_json'] = json.dumps(issues.parse_xbrl(text), ensure_ascii=False)
            rows.at[i, 'xbrl_status'] = 'ok'
        except Blocked:
            rows.at[i, 'xbrl_status'] = 'pending'
            blocked = True
            report['issue_xbrl_blocked'] = True
            report['notes'].append('NSE refused a further-issue XBRL; the rest wait for the next run')
        except Exception as exc:  # noqa: BLE001 -- one bad file must not stop the rest
            rows.at[i, 'xbrl_status'] = f'failed: {type(exc).__name__}'
    report['issue_xbrl_fetched'] = fetched
    return rows


def results_filings(nse: NSEClient, raw: RawStore | None, start: date, today: date, report: dict) -> pd.DataFrame:
    """Every financial-results filing NSE lists for [start, today], page by page until its totalCount (or a
    page with nothing new), one window of at most 31 days at a time so that a backfill of years is not cut at
    the page limit. A refusal goes up (Blocked)."""
    seen, frames, total_all = set(), [], 0
    lo = start
    while lo <= today:
        hi = min(lo + timedelta(days=30), today)
        total, got, retried = None, 0, False
        page = 1
        while page <= 100:
            url = nse.integrated_results_url(lo, hi, page, RESULTS_PAGE)
            text = nse.get(url, as_json=False)
            store_raw(raw, 'results_list', text, url, report, 'application/json',
                      {'from': lo.isoformat(), 'to': hi.isoformat(), 'page': page})
            j = json.loads(text)
            total = j.get('totalCount') if isinstance(j, dict) else None
            df = results.filing_rows(j.get('data', []) if isinstance(j, dict) else j)
            df = df[~df['seq_id'].isin(seen)]
            if df.empty:
                # A page with nothing new before NSE's own count is reached is not the end of the list: on the runner
                # NSE has answered a page with no rows mid-list (12 Nov 2026: 19 Oct 2025 - 16 Jan 2026 listed 1,400 of
                # 4,287). Ask once more; then say the window is short, so the backfill reruns it instead of moving on.
                if total is not None and got < int(total) and not retried:
                    retried = True
                    continue
                break
            retried = False
            seen.update(df['seq_id'])
            got += len(df)
            frames.append(df)
            if total is not None and got >= int(total):
                break
            page += 1
        if total is not None and got < int(total):
            report['notes'].append(f'results: fetch failed (listing short: {got} of {int(total)} for '
                                   f'{lo.isoformat()}..{hi.isoformat()})')
        total_all += int(total or 0)
        lo = hi + timedelta(days=1)
    report['results_listed'], report['results_total'] = len(seen), total_all
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=results.FILING_COLUMNS)


def fetch_results_xbrl(nse: NSEClient, raw: RawStore | None, rows: pd.DataFrame, known: pd.DataFrame | None,
                       report: dict, max_xbrl: int = MAX_RESULTS_XBRL_PER_RUN, workers: int = 1,
                       pause: tuple = (0.4, 0.9)) -> pd.DataFrame:
    """Each listed filing's XBRL read once (raw kept in raw_v2): facts already read are carried over, filings
    'pending' in the archive (refused or over the cap on an earlier night) are retried even when the window no
    longer lists them, newest first. `workers` > 1 fetches that many files at once, each worker with its own
    session and the short `pause` (a backfill of years); the nightly run keeps one worker and NSE's usual pause.
    A refusal stops every worker; what was not fetched stays pending."""
    rows = rows.copy()
    prev = known.set_index('event_id') if known is not None and not known.empty else None
    if prev is not None:
        # a file that failed to load or to read is asked for again too: 13 results of July 2025 (L&T's March quarter) failed once and stayed blank
        pending = known[known['xbrl_status'].astype('string').str.match('pending$|failed').fillna(False)
                        & ~known['event_id'].isin(rows['event_id'])]
        rows = pd.concat([rows, pending[[c for c in results.FILING_COLUMNS if c in pending.columns]]], ignore_index=True)
    rows['xbrl_status'] = rows['xbrl_status'].astype(object)
    rows['xbrl_json'] = rows['xbrl_json'].astype(object)
    todo = []
    for i, row in rows.sort_values('broadcast_at', ascending=False, kind='stable', na_position='last').iterrows():
        eid = row['event_id']
        if prev is not None and eid in prev.index and str(prev.at[eid, 'xbrl_status']) == 'ok':
            rows.at[i, 'xbrl_status'], rows.at[i, 'xbrl_json'] = 'ok', prev.at[eid, 'xbrl_json']
            continue
        url = row['xbrl_url']
        if not isinstance(url, str) or not url.startswith('http'):
            rows.at[i, 'xbrl_status'] = 'no_xbrl'
            continue
        if results.nse_has_no_file(row.get('xbrl_size')):   # NSE lists the file at 0 bytes: nothing to fetch
            rows.at[i, 'xbrl_status'] = results.NO_FILE
            continue
        if len(todo) >= max_xbrl:
            rows.at[i, 'xbrl_status'] = 'pending'
            continue
        todo.append((i, url))
    fetched, blocked = 0, False
    stop = threading.Event()
    local = threading.local()

    def get(url):
        if stop.is_set():
            return 'skipped', None
        client = nse if workers <= 1 else getattr(local, 'client', None)
        if client is None:
            client = local.client = NSEClient(pause=pause)
        try:
            return 'ok', client.xbrl(url)
        except Blocked:
            stop.set()
            return 'blocked', None
        except Exception as exc:  # noqa: BLE001 -- one bad file must not stop the rest
            if str(exc).startswith('HTTP 404'):   # 15 Nov 2026: NSE lists the filing but has no file at its link
                return results.NO_FILE, None
            return f'failed: {type(exc).__name__}', None

    if workers <= 1:
        answers = (get(url) for _, url in todo)
        pool = None
    else:
        pool = ThreadPoolExecutor(max_workers=workers)
        answers = pool.map(get, [url for _, url in todo])
    try:
        for (i, url), (state, text) in zip(todo, answers):
            if state == 'ok':
                fetched += 1
                store_raw(raw, 'results_xbrl', text, url, report, 'application/xml')
                try:
                    rows.at[i, 'xbrl_json'] = json.dumps(results.parse_xbrl(text), ensure_ascii=False)
                    rows.at[i, 'xbrl_status'] = 'ok'
                except Exception as exc:  # noqa: BLE001
                    rows.at[i, 'xbrl_status'] = f'failed: {type(exc).__name__}'
            elif state in ('blocked', 'skipped'):
                rows.at[i, 'xbrl_status'] = 'pending'
                if state == 'blocked' and not blocked:
                    blocked = True
                    report['results_xbrl_blocked'] = True
                    report['notes'].append('NSE refused a results XBRL; the rest wait for the next run')
            else:
                fetched += 1
                rows.at[i, 'xbrl_status'] = state
    finally:
        if pool is not None:
            pool.shutdown(wait=True)
    report['results_xbrl_fetched'] = fetched
    return rows


def reparse_results_raw(r2, known: pd.DataFrame | None, report: dict, workers: int = 16) -> pd.DataFrame:
    """Results filings NSE listed (every listing page kept in raw_v2/nse/results_list/) that are not in the archive,
    with no NSE call (15 Nov 2026: 2,442 filings, 2,021 of the June 2026 quarter broadcast in July-August, were listed
    and mostly fetched by a backfill whose archive write never happened). Each takes its newest listing row; its XBRL is
    read from raw_v2/nse/results_xbrl/ when kept (status ok, or failed when it does not parse), else it is marked
    pending, so the nightly run fetches it (pending filings are retried outside the window). Counts in the report."""
    have = set(known['event_id']) if known is not None and not known.empty else set()

    def record(k):
        try:
            return json.loads(get(r2, k) or b'{}')
        except ValueError:
            return {}
    with ThreadPoolExecutor(workers) as ex:
        lrecs = list(ex.map(record, [k for k in list_keys(r2, RESULTS_LIST_FETCHES) if k.endswith('.json')]))
        xrecs = list(ex.map(record, [k for k in list_keys(r2, RESULTS_XBRL_FETCHES) if k.endswith('.json')]))
    lrecs = sorted((r for r in lrecs if r.get('http_status') == 200 and r.get('blob_key')),
                   key=lambda r: r.get('fetched_at_utc', ''))

    def page(r):
        try:
            j = json.loads(get_blob(r2, r['blob_key']))
            return results.filing_rows(j.get('data', []) if isinstance(j, dict) else j)
        except Exception:  # noqa: BLE001 -- counted below
            return None
    with ThreadPoolExecutor(workers) as ex:
        pages = list(ex.map(page, lrecs))
    counts = {'listing_pages': len(pages), 'listing_pages_unreadable': sum(p is None for p in pages)}
    frames = [p for p in pages if p is not None and not p.empty]
    if not frames:
        report['results_reparse'] = counts
        return pd.DataFrame(columns=results.FILING_COLUMNS)
    listed = pd.concat(frames, ignore_index=True).drop_duplicates('event_id', keep='last')   # newest page last
    rows = listed[~listed['event_id'].isin(have)].reset_index(drop=True)
    blob_of = {}
    for r in sorted(xrecs, key=lambda r: r.get('fetched_at_utc', '')):
        if r.get('http_status') == 200 and r.get('url') and r.get('blob_key'):
            blob_of[r['url']] = r['blob_key']

    def read(url):
        key = blob_of.get(url) if isinstance(url, str) else None
        if key is None:
            return 'pending', None
        body = get_blob(r2, key)
        if body is None:
            return 'pending', None
        if key.endswith('.gz'):   # stored gzipped by the collector (GZIP_RAW)
            body = gzip.decompress(body)
        try:
            return 'ok', json.dumps(results.parse_xbrl(body), ensure_ascii=False)
        except Exception as exc:  # noqa: BLE001
            return f'failed: {type(exc).__name__}', None
    with ThreadPoolExecutor(workers) as ex:
        out = list(ex.map(read, rows['xbrl_url']))
    rows['xbrl_status'] = [s for s, _ in out]
    rows['xbrl_json'] = [j for _, j in out]
    no_link = ~rows['xbrl_url'].astype(str).str.startswith('http')
    rows.loc[no_link, 'xbrl_status'] = 'no_xbrl'
    rows.loc[rows['xbrl_size'].map(results.nse_has_no_file) & rows['xbrl_status'].ne('ok'), 'xbrl_status'] = results.NO_FILE
    counts.update(listed_filings=int(listed['event_id'].nunique()), missing_from_archive=len(rows),
                  status=rows['xbrl_status'].astype(str).str.split(':').str[0].value_counts().to_dict())
    report['results_reparse'] = counts
    return rows


def issue_coverage(arch: pd.DataFrame | None) -> dict:
    """Filings per kind and stage, and XBRL status counts. Counts only."""
    if arch is None or arch.empty:
        return {}
    text = arch['xbrl_status'].astype('string')
    status = text.fillna('none').str.split(':').str[0]
    failed = text.dropna()
    return {'filings': {f'{k}/{s}': int(n) for (k, s), n in arch.groupby(['kind', 'stage']).size().items()},
            'xbrl_status': {k: int(v) for k, v in status.value_counts().items()},
            'xbrl_failure_types': {k: int(v) for k, v in failed[failed.str.startswith('failed')].value_counts().items()},
            'pending_xbrl': int((status == 'pending').sum())}


GROUP_BATCHES = 'archive/nse_events/promoter_group/'


def write_promoter_group(r2, batch: list, master: SecurityMaster, run_date: str, now: datetime) -> dict:
    """Promoter-group members parsed tonight -> a new write-once batch file
    (archive/nse_events/promoter_group/batch=<run time>.parquet, never
    rewritten), then clean/current/promoter_group.parquet rebuilt from every
    batch (insiders_clean/promoter_group.clean_members). Counts for the report."""
    entry = {'filings_parsed': len(batch), 'members_parsed': int(sum(len(b) for b in batch))}
    rows = pd.concat([b for b in batch if b is not None and not b.empty], ignore_index=True) \
        if any(b is not None and not b.empty for b in batch) else None
    if rows is not None:  # filings that name no member (no promoter group) add no rows
        key = f'{GROUP_BATCHES}batch={now:%Y-%m-%dT%H%M%S}.parquet'
        if get(r2, key) is None:
            put_parquet(r2, key, rows)
            entry['batch_written'] = key
    keys = sorted(k for k in list_keys(r2, GROUP_BATCHES) if k.endswith('.parquet'))
    if not keys:
        return entry
    table, counts = promoter_group.clean_members([read_parquet(r2, k) for k in keys])
    entry.update(batches=len(keys), **counts)
    if not table.empty:
        table = add_identity(table, master)
        table['isin'] = table['isin'].astype('string')
        put_parquet(r2, 'clean/current/promoter_group.parquet', table)
    return entry


HOLDER_BATCHES = 'archive/nse_events/public_holders/'


def write_public_holders(r2, batch: list, master: SecurityMaster, now: datetime) -> dict:
    """Public holders over 1% parsed tonight -> a new write-once batch file
    (archive/nse_events/public_holders/batch=<run time>.parquet, never
    rewritten), then clean/current/public_holders.parquet rebuilt from every
    batch (insiders_clean/public_holders.clean_holders). Counts for the report."""
    frames = [b for b in batch if b is not None and not b.empty]
    entry = {'filings_parsed': len(batch), 'holders_parsed': int(sum(len(b) for b in frames))}
    if frames:
        key = f'{HOLDER_BATCHES}batch={now:%Y-%m-%dT%H%M%S}.parquet'
        if get(r2, key) is None:
            put_parquet(r2, key, pd.concat(frames, ignore_index=True))
            entry['batch_written'] = key
    keys = sorted(k for k in list_keys(r2, HOLDER_BATCHES) if k.endswith('.parquet'))
    if not keys:
        return entry
    table, counts = public_holders.clean_holders([read_parquet(r2, k) for k in keys])
    entry.update(batches=len(keys), **counts)
    if not table.empty:
        table = add_identity(table, master)
        table['isin'] = table['isin'].astype('string')
        put_parquet(r2, 'clean/current/public_holders.parquet', table)
    return entry


REPORT_KEY = 'reports/nse_events/latest_{}.json'
EMPTY_NOTE_DAYS = 7   # a window this long with no row is said in the notes (C4)
QUIET_DAYS = 5        # the pledge feed's newest filing this many days before the run: said in the notes (17 Dec 2026)


def units_check(stream: str, clean: pd.DataFrame, entry: dict, report: dict) -> None:
    """Percent columns in range (insiders_clean/units): counted on the stream and named in the night's notes."""
    found = units.check(clean)
    if found:
        entry['pct_check'] = found
        report['notes'].append(f'{stream}: percent columns out of unit or range: ' + ', '.join(
            f"{c} ({v['out_of_range']} out of range{', looks like fractions' if v['looks_like_fractions'] else ''})"
            for c, v in found.items()))


def publish_report(r2, report: dict, dataset: str) -> None:
    """The night's report in R2 (reports/nse_events/latest_all.json for the nightly run), so the site's Data health
    page shows the exchange's own counts (results: NSE's totalCount against what we listed) and the night's notes.
    A failed write is printed, never fatal: the data the run wrote is already in R2 (13 Nov 2026)."""
    try:
        put(r2, REPORT_KEY.format(dataset), json.dumps(report, default=str).encode('utf-8'), 'application/json')
    except Exception as exc:  # noqa: BLE001
        print(f'  report not published: {type(exc).__name__}: {exc}')


def month_windows(start: date, end: date, step: int = 31) -> list[tuple[date, date]]:
    """A long window in pieces of at most `step` days, oldest first (the nightly's ten days are one piece). NSE's stake filings (Reg 29) were
    only ever asked for the last ten days, so the table began in September 2026 (found 28 Dec 2026): `--dataset sast --days 450` fills it."""
    out = []
    while start <= end:
        hi = min(end, start + timedelta(days=step - 1))
        out.append((start, hi))
        start = hi + timedelta(days=1)
    return out


def run(r2, nse: NSEClient, today: date, days: int, streams=STREAMS, max_xbrl: int = MAX_XBRL_PER_RUN,
        raw=None, backfill_from: date | None = None, max_issue_xbrl: int = MAX_ISSUE_XBRL_PER_RUN,
        now: datetime | None = None, max_results_xbrl: int = MAX_RESULTS_XBRL_PER_RUN, results_workers: int = 1,
        results_window: tuple | None = None, reparse_raw: bool = False) -> dict:
    run_date = today.isoformat()
    start = today - timedelta(days=days)
    report = {'run_date': run_date, 'window': [start.isoformat(), run_date], 'streams': {}, 'notes': []}
    if backfill_from:
        report['meetings_backfill_from'] = backfill_from.isoformat()
    master = security_master(r2, run_date, report['notes'])
    blocked = False
    members: list = []
    holders: list = []
    for stream in streams:
        entry = report['streams'].setdefault(stream, {})
        new = None
        if not blocked:
            nse.on_response = (raw_hook(raw, stream, {'from': start.isoformat(), 'to': run_date})
                               if raw is not None and stream in RAW_STREAMS else None)
            try:
                if stream == 'sast':
                    new = parsers.parse_sast([r for lo, hi in month_windows(start, today) for r in nse.sast_reg29(lo, hi)])
                elif stream == 'actions':
                    new, entry['dropped_other_purposes'] = fetch_actions(nse, start, today if backfill_from else today + timedelta(days=ACTIONS_AHEAD), raw, backfill_from)
                    if not backfill_from:
                        new, coming = archive.not_yet(new, today)
                        entry['announced_ahead'] = len(coming)
                        put_parquet(r2, 'clean/current/coming_actions.parquet', add_identity(coming, master) if len(coming) else coming)
                    new = pd.concat([filed_actions(), new], ignore_index=True).drop_duplicates('event_id', keep='last')
                elif stream == ISSUES:
                    known = merge_into_archive(r2, stream, None, run_date)[0]
                    iraw = raw if raw is not None else RawStore(r2, BUCKET, collector='collectors.nse_events.run_daily')
                    new = fetch_issue_xbrl(nse, iraw, issue_filings(nse, iraw, start, today, report), known, report,
                                           max_issue_xbrl)
                    blocked = bool(report.get('issue_xbrl_blocked'))
                elif stream == RESULTS and reparse_raw:   # no NSE call: listed filings missing from the archive
                    known = merge_into_archive(r2, stream, None, run_date)[0]
                    new = reparse_results_raw(r2, known, report)
                elif stream == RESULTS:
                    known = merge_into_archive(r2, stream, None, run_date)[0]
                    rraw = raw if raw is not None else RawStore(r2, BUCKET, collector='collectors.nse_events.run_daily')
                    lo, hi = results_window or (start, today)
                    new = fetch_results_xbrl(nse, rraw, results_filings(nse, rraw, lo, hi, report), known, report,
                                             max_results_xbrl, results_workers)
                    blocked = bool(report.get('results_xbrl_blocked'))
                elif stream == 'meetings':
                    new, entry['dropped_routine'] = fetch_meetings(nse, start, today, raw, backfill_from)
                elif stream == 'tenders':
                    new = parsers.parse_tender_offers(nse.tender_offers_past(), nse.tender_offers_active())
                elif stream == 'daily_buybacks':
                    new = parsers.parse_daily_buybacks(nse.daily_buybacks(start, today))
                elif stream == ENCUMBRANCES:
                    new = parsers.parse_encumbrances(nse.encumbrances(start, today))
                elif reparse_raw:   # no NSE call: the kept XBRLs, read again
                    report['shareholding_reparse'] = reparse_shareholding_raw(r2, holders=holders, run_date=run_date, members=members)
                else:
                    if raw is not None:   # the listing raw (C13); the XBRL files after it are kept by fetch_xbrl
                        nse.on_response = raw_hook(raw, 'shareholding_list', {'from': start.isoformat(), 'to': run_date})
                    listing = parsers.parse_shareholding_listing(nse.shareholding_filings(start, today))
                    nse.on_response = None
                    known = merge_into_archive(r2, stream, None, run_date)[0]
                    new = fetch_xbrl(nse, listing, known, report, max_xbrl, members, raw, run_date, holders)
                    blocked = bool(report.get('xbrl_blocked'))
            except Blocked as exc:
                blocked = True
                report['notes'].append(f'{stream}: NSE refused ({exc}); no further NSE calls tonight')
            except Exception as exc:  # noqa: BLE001 -- one stream failing must not stop the others
                report['notes'].append(f'{stream}: fetch failed ({type(exc).__name__}: {exc})')
        # Actions and meetings come with the rows the tables leave out (kept = false, drop_reason; 21 Nov 2026: every
        # raw row is archived). `fetched` counts the kept rows, as before.
        kept_new = archive.kept_mask(new) if new is not None else None
        entry['fetched'] = 0 if new is None else int(kept_new.sum())
        if new is not None and (~kept_new).any():
            entry['archived_not_kept'] = {str(k): int(v) for k, v in
                                          new.loc[~kept_new, archive.DROP_REASON].value_counts().items()}
        if new is not None and len(new) == 0 and days >= EMPTY_NOTE_DAYS:
            # Empty is not "nothing happened" (synthesis C4, 13 Nov 2026: the NSE pledge feed answered [] for 2-12 Nov
            # while Reg 31 filings lag a median 8 days; BSE SAST [] for a week while NSE listed 30): said, not assumed.
            entry['empty_unconfirmed'] = True
            report['notes'].append(f'{stream}: NSE returned no rows for the last {days} days; empty, not confirmed as no events')
        arch, added, parts = merge_into_archive(r2, stream, new, run_date)
        entry.update(added=added, partitions_written=parts, archive_rows=0 if arch is None else len(arch))
        if arch is None or arch.empty:
            continue
        if stream == ENCUMBRANCES:
            # 9-16 Dec 2026: every run fetched the same 13 filings and added none, so "fetched" was never 0 and the empty
            # note (C4) never showed; the Stakes page said "No pledge filings in the period". The newest filing's day
            # is what says the feed has gone quiet.
            newest = pd.to_datetime(arch['broadcast_date'], errors='coerce').max()
            entry['newest_filed'] = None if pd.isna(newest) else newest.date().isoformat()
            if pd.notna(newest) and (pd.Timestamp(run_date) - newest.normalize()).days >= QUIET_DAYS:
                entry['quiet_since'] = entry['newest_filed']
                report['notes'].append(f'{stream}: NSE has listed nothing made public after {entry["newest_filed"]}; '
                                       'quiet, not confirmed as no pledges (BSE\'s Reg 31 filings: clean/current/bse_reg31)')
        if stream == ISSUES:   # cleaned by scripts/clean_writer.py, which reads this archive
            entry['coverage'] = issue_coverage(arch)
            continue
        if stream == RESULTS:   # one row per filing with its summary; the full facts stay in the archive
            entry['xbrl'] = arch['xbrl_status'].astype(str).value_counts().to_dict()
            report['pending_results'] = int(entry['xbrl'].get('pending', 0))
            clean = add_identity(results.clean(arch), master)
            entry['unmatched_securities'] = int(clean['unmatched_security'].sum())
            entry['clean_rows'] = len(clean)
            put_parquet(r2, f'clean/current/{stream}.parquet', clean)
            continue
        arch, not_kept = archive.clean_view(arch)   # the rows and columns the clean table is built from
        if not_kept:
            entry['archive_not_kept'] = not_kept
        if arch.empty:
            continue
        clean = add_identity(arch, master)
        if stream == 'sast' and 'raw_json' in clean:   # rows stored before the column existed
            filed = clean['instrument'] if 'instrument' in clean else pd.Series(None, index=clean.index, dtype=object)
            clean['instrument'] = filed.where(filed.notna(), clean['raw_json'].map(parsers.sast_instrument))
            entry['instrument'] = clean['instrument'].fillna('not filed').value_counts().to_dict()
        if stream == 'actions':   # rows stored before trusts' distributions were read (27 Dec 2026): the amount is in the line itself
            clean = rights_terms.correct(clean, entry)
            clean = rights_terms.face_of_the_day(clean, entry)
            # ... and before a second dividend typed short was added (28 Dec 2026): the line is read again, a stored figure kept where it has none
            dv = clean['purpose'].eq('dividend')
            had = pd.to_numeric(clean.loc[dv, 'dividend_per_share'], errors='coerce')
            read = pd.to_numeric(clean.loc[dv, 'subject'].map(parsers.dividend_amount), errors='coerce').fillna(had)
            clean.loc[dv, 'dividend_per_share'] = read
            whole = parsers.special_counted_twice(clean, read_parquet(r2, 'clean/current/bse_actions.parquet'))
            clean.loc[whole.index, 'dividend_per_share'] = whole
            entry['special_dividend_counted_once'] = len(whole)
            entry['dividend_amount_read_from_line'] = int((read.notna() & (had.isna() | (read - had).abs().gt(1e-6))).sum())
        if stream == 'sast':
            clean, entry['refiled_removed'] = parsers.drop_sast_refilings(clean)
            # holders that are not investors (a lender's trustee, a law firm, a whole promoter stake out as "Others"):
            # kept, with the reason the pages hold them back for (insiders_clean/sast.py, 19 Nov 2026)
            clean, entry['held_back'] = sast_rules.hold_back(clean)
            known = sast_rules.promoters_known(*(read_parquet(r2, f'clean/current/{t}.parquet') for t in sast_rules.PROMOTER_LISTS))
            entry['promoters_named_elsewhere'] = sast_rules.mark_promoters(clean, known)
            entry['passed_to_owner'] = sast_rules.passed_to_owner(clean, read_parquet(r2, 'clean/current/bse_sast.parquet'))
        if stream == ENCUMBRANCES:
            clean, entry['refiled_removed'] = parsers.drop_encumbrance_refilings(clean)
            clean, entry['percent_from_shares'] = sast_rules.pledge_percents(
                clean, *(read_parquet(r2, f'clean/current/{x}.parquet') for x in ('shareholding', 'bse_shareholding')))
        if stream == 'shareholding':
            clean = clean_shareholding(clean)
            entry['promoter_pct_from_filing'] = ownership.fresh_promoter_pct(clean, 'symbol')
            clean, entry['passing_jumps_held'] = ownership.hold_passing_jumps(clean, 'symbol')
            entry['coverage'] = shareholding_coverage(clean)
            report['pending_xbrl'] = entry['coverage']['pending_xbrl']
            report['pending_members'] = entry['coverage']['pending_members']
            report['pending_categories'] = entry['coverage']['pending_categories']
        entry['unmatched_securities'] = int(clean['unmatched_security'].sum())
        entry['isin_replaced'] = int(clean['isin_filed'].notna().sum())   # a retired ISIN filed, the current one used
        entry['clean_rows'] = len(clean)
        units_check(stream, clean, entry, report)
        put_parquet(r2, f'clean/current/{stream}.parquet', clean)
    nse.on_response = None
    if {'tenders', 'daily_buybacks', 'actions'} & set(streams):
        try:  # a failure here must never stop the event tables
            build_buybacks(r2, master, run_date, report)
        except Exception as exc:  # noqa: BLE001
            report['notes'].append(f'buybacks: failed ({type(exc).__name__}: {exc})')
    if 'shareholding' in streams:
        try:  # a failure here must never cost the shareholding table written above
            report['promoter_group'] = write_promoter_group(
                r2, members, master, run_date, now or datetime.now(timezone.utc))
        except Exception as exc:  # noqa: BLE001
            report['notes'].append(f'promoter_group: failed ({type(exc).__name__}: {exc})')
        try:  # nor the promoter group's
            report['public_holders'] = write_public_holders(
                r2, holders, master, now or datetime.now(timezone.utc))
        except Exception as exc:  # noqa: BLE001
            report['notes'].append(f'public_holders: failed ({type(exc).__name__}: {exc})')
        unread = report.get('public_holders_unmapped') or report.get('shareholding_reparse', {}).get('public_holders_unmapped')
        if unread:
            report['notes'].append('public_holders: named holders in sections not read: ' + ', '.join(
                f'{k} ({v})' for k, v in unread.items()))
    report['nse_calls'] = nse.calls
    put(r2, f'clean/reports/nse_events/{run_date}.json', json.dumps(report, indent=2, default=str).encode(),
        'application/json')
    return report


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--days', type=int, default=10)
    ap.add_argument('--dataset', choices=('all',) + STREAMS, default='all')
    ap.add_argument('--max-xbrl', type=int, default=MAX_XBRL_PER_RUN,
                    help='shareholding pledge files to fetch this run (NSE rate-limits by IP)')
    ap.add_argument('--from', dest='backfill_from', type=date.fromisoformat, default=None,
                    help='board meetings or corporate actions only: backfill month by month from this date (YYYY-MM-DD)')
    ap.add_argument('--max-issue-xbrl', type=int, default=MAX_ISSUE_XBRL_PER_RUN,
                    help='further-issue XBRL files to fetch this run')
    ap.add_argument('--max-results-xbrl', type=int, default=MAX_RESULTS_XBRL_PER_RUN,
                    help='financial-results XBRL files to fetch this run')
    ap.add_argument('--results-from', type=date.fromisoformat, default=None,
                    help='results only: list this window [from, to] instead of the last --days (a backfill, window by window)')
    ap.add_argument('--results-to', type=date.fromisoformat, default=None)
    ap.add_argument('--reparse-raw', action='store_true',
                    help='no NSE call. shareholding: fill the investor-type columns from the XBRLs kept in raw_v2/; '
                         'results: add listed filings missing from the archive, from the kept listings and XBRLs')
    ap.add_argument('--results-workers', type=int, default=1,
                    help='results XBRL files fetched at once (a backfill of years); 1 = one at a time with NSE\'s pause')
    args = ap.parse_args(argv)
    today = datetime.now(IST).date()
    streams = STREAMS if args.dataset == 'all' else (args.dataset,)
    if args.backfill_from and streams not in (('meetings',), ('actions',)):
        ap.error('--from needs --dataset meetings or actions')
    if args.reparse_raw and streams not in (('shareholding',), ('results',)):
        ap.error('--reparse-raw needs --dataset shareholding or results')
    r2 = r2_client()
    report = run(r2, NSEClient(), today, args.days, streams, args.max_xbrl,
                 raw=RawStore(r2, bucket=BUCKET, collector='nse_events'), backfill_from=args.backfill_from,
                 max_issue_xbrl=args.max_issue_xbrl, max_results_xbrl=args.max_results_xbrl,
                 results_workers=args.results_workers,
                 results_window=(args.results_from, args.results_to or today) if args.results_from else None,
                 reparse_raw=args.reparse_raw)
    Path('nse_events_report.json').write_text(json.dumps(report, default=str))  # read by the workflow's continue step
    publish_report(r2, report, args.dataset)
    for name, s in report['streams'].items():
        print(f'  {name}: {s}')
    if 'shareholding_reparse' in report:
        print(f'  shareholding_reparse: {report["shareholding_reparse"]}')
    if 'results_reparse' in report:
        print(f'  results_reparse: {report["results_reparse"]}')
    if 'promoter_group' in report:
        print(f'  promoter_group: {report["promoter_group"]}')
    if 'public_holders' in report:
        print(f'  public_holders: {report["public_holders"]}')
    for n in report['notes']:
        print(f'  note: {n}')
    print(f'  NSE calls: {report["nse_calls"]}; bucket {"set" if BUCKET else "MISSING"}')
    # A stream that failed must turn the run red (everything else is written by now): results failed every night
    # from 19 to 22 Oct 2026 on a missing client method while the run kept reporting success.
    failed = [n for n in report['notes'] if ': fetch failed (' in n or ': failed (' in n]
    if failed:
        for n in failed:
            print(f'::error::{n}')
        sys.exit(1)


if __name__ == '__main__':
    main()
