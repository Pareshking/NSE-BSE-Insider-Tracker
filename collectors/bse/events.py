"""BSE SAST (Reg 29), corporate actions, board meetings and shareholding
patterns -> archive/ and clean/.

    python -m collectors.bse.events                          # nightly: last 30 days
    python -m collectors.bse.events --from 2025-10-08 --to 2026-10-12 --dataset sast   # history, resumable
    python -m collectors.bse.events --days 30 --dry-run      # fetch and count, write nothing
    python -m collectors.bse.events --from 2025-07-01 --dataset meetings          # results dates back to Jul 2025
    python -m collectors.bse.events --from 2025-10-08 --dataset shareholding --max-xbrl 900   # catch-up

Each answer is stored in raw_v2/bse/{sast|corporate_actions|board_meetings|
shareholding_filings|shareholding_xbrl}/ first. Rows are
merged into archive/bse_events/{stream}/year=YYYY.parquet by event_id (a hash
of the fields that identify the disclosure or action, so fetching it again
never adds it twice); the year is the row's own date. Then
clean/current/bse_{stream}.parquet is rebuilt from the whole archive, each row
linked to NSE's clean table where NSE has the same disclosure or action
(insiders_clean/bse_events.py), and clean/reports/bse_events/{date}.json says
what was fetched, added, dropped, linked and left empty.

SAST answers [] for some windows that do hold rows (client.py), so every
window is read as three tilings (the whole window, 7-day pieces, and 7-day
pieces shifted by 3 days); a 7-day piece that answers [] is split in halves
down to one day, and the rows of all tilings are united by event_id. Weekdays with no
row in any tiling are listed in the report: a holiday, a day with no
disclosure, or a day BSE did not answer for.

History (--from/--to) goes month by month and records the months done in
archive/_backfill/bse_{stream}.json, so a rerun resumes; the nightly window is
always fetched again (late filings). A 401/403/429 stops all further BSE calls
for the run; what was fetched is still stored.

Board meetings are announced ahead, so their window runs AHEAD_DAYS past the
end (as NSE's collector does): nightly [today - days, today + 60]. A meeting
moved to a new date comes back once at the new date and once, flagged, at the
old one; the clean step drops the old date. One board-meetings call can leave
rows out (meetings_window), so each window is read whole and in 15-day
pieces, the rows united; the report counts rows only one reading had.

Shareholding (the companies NSE's list does not carry; NSE's filing wins for a
company on both): a company whose ISIN is in NSE's
clean/current/shareholding.parquet is left out and counted. An NSE-listed
company that NSE's list leaves out (Abbott India, MCX: audit 22 Oct) is read
here; without NSE's table, a company with an NSE symbol is left out. "Left
out" means not read and not in the clean table: every listed filing is
archived (21 Nov 2026), a company left to NSE with `left_to_nse` set and
xbrl_status `on_nse`. --shp-from-raw archives the filings of every list kept
in raw_v2 that the archive lacks (no list call). BSE's filings list is asked for a period back from
today (client.py), three months nightly and every filing in history mode (14 Dec 2026: the 15-day and
one-year periods answer an empty object). The holdings
are only in each filing's inline XBRL, read once per filing with NSE's parsers
into NSE's columns (promoter and public %, promoter pledge, ownership by
investor type, the promoter-group members), newest quarter first, at most
--max-xbrl a run; the rest stay `pending` and are retried on later runs, so
repeated history runs catch up. The newest submission of a company's quarter
is read and older ones are marked `superseded`. Members go to a write-once
batch under archive/bse_events/promoter_group/ and
clean/current/bse_promoter_group.parquet is rebuilt from all batches (the
clean step links insider filings through it, as through NSE's list). The
public shareholders over 1% of the same filings go to write-once batches under
archive/bse_events/public_holders/ and clean/current/bse_public_holders.parquet
(NSE's columns, insiders_clean/public_holders.py). --holders-from-raw reads them
from the XBRLs already kept in raw_v2 (filings read before 11 Dec 2026), with no
BSE call; with --dry-run it only counts.

--dataset takes one stream, a comma list (`meetings,shareholding`) or `all`.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'scripts'))

from collectors.bse import depository, offers, parsers, rights
from collectors.bse.client import BSEClient, Blocked, Failed
from collectors.nse_events import parsers as nse_parsers
from insiders_clean import archive, bse_events, promoter_group, public_holders
from insiders_clean import depository as depository_rules
from insiders_clean import sast as sast_rules
from insiders_clean.rights_terms import correct

STREAMS = ('sast', 'actions', 'meetings', 'shareholding')
DATE_COLUMN = {'sast': 'trade_date_to', 'actions': 'ex_date', 'meetings': 'meeting_date', 'shareholding': 'quarter_end'}
NSE_TABLE = {'sast': 'clean/current/sast.parquet', 'actions': 'clean/current/actions.parquet',
             'meetings': 'clean/current/meetings.parquet'}
IST = timezone(timedelta(hours=5, minutes=30))
NIGHTLY_DAYS = 30  # SAST disclosures arrive days or weeks after the trade
TILE_DAYS, TILE_SHIFT = 7, 3
AHEAD_DAYS = 60    # board meetings, as NSE's collector
MEETING_PIECE_DAYS = 15   # board meetings are read whole and in pieces of this size (meetings_window)
# BSE's periods (checked 14 Dec 2026): 1 today, 2 a week, 5 three months, 0 every filing; 3 (15 days), 4 (a month)
# and 6 (a year) answer '{}' since 12 Dec 2026. Filings already archived are not read again, so a longer list costs
# one bigger answer (about 6,200 rows, 2 MB) and covers nights the run was missed.
SHP_FLAG_NIGHTLY, SHP_FLAG_HISTORY = 5, 0
# Flag 0 lists every filing BSE holds, years back (454,872 on 15 Dec 2026). They are archived as BSE sent them, but an
# XBRL is read only from this quarter on: the quarter before the product window (8 Oct 2025), the base of the first
# quarter's change. An older filing is `before_window`, not `pending` (111,835 were queued pending after the 15 Dec run).
SHP_FIRST_QUARTER = pd.Timestamp('2025-06-30')
# `left_to_nse` of a listed filing whose company NSE's collector holds (its XBRL is not read here): its ISIN is in NSE's
# shareholding table, or (no NSE table) the company has an NSE symbol. Blank for a company read from BSE.
LEFT_IN_TABLE, LEFT_NSE_SYMBOL = 'isin_in_nse_table', 'nse_symbol'
SHP_LIST_RAW = 'raw_v2/bse/shareholding_filings/fetches/'
MAX_XBRL_PER_RUN = 150                      # ~5 s each one at a time: about 13 minutes; XBRL_WORKERS side by side
# BSE is slow to answer, not slow to allow (industry speed test 20 Nov 2026, PR #313/#315: 3.5 s an answer one at a
# time, 0.13 s four at a time, no refusal). The nightly spent ~25 of its 37 minutes here, holding the r2-archive-writes
# group. The XBRL files are fetched by XBRL_WORKERS clients side by side (each its own session, XBRL_WORKER_PACE pause,
# no browser fallback); the first refusal stops them all; the files are then read in the same order as before.
XBRL_WORKERS = 4
XBRL_WORKER_PACE = (1.0, 2.0)
GROUP_BATCHES = 'archive/bse_events/promoter_group/'
# Public shareholders over 1% (Tables III and IV) of BSE-only companies, from the same inline XBRL, read with NSE's
# parser (owner, 11 Dec 2026: build it, reference data only, never a ranking or a signal). Write-once batches here;
# clean/current/bse_public_holders.parquet rebuilt from all of them; the site shows them beside NSE's public_holders.
HOLDER_BATCHES = 'archive/bse_events/public_holders/'
SHP_XBRL_RAW = 'raw_v2/bse/shareholding_xbrl/fetches/'
NSE_SHAREHOLDING = 'clean/current/shareholding.parquet'
# Columns read from a filing's XBRL, as NSE's collector reads them (collectors/nse_events/run_daily.py): pledges and
# totals, the member list's summary, the holding %s, and ownership by investor type (run_daily.CATEGORY_COLS).
SHP_BASE = ('xbrl_status', 'xbrl_error', 'promoter_shares', 'total_shares', 'promoter_pledged_shares',
            'promoter_encumbered_shares', 'promoter_pledge_pct', 'promoter_encumbered_pct', 'no_promoter_group',
            'promoter_holding_pct', 'public_holding_pct', 'employee_trust_pct', 'members_status', 'promoter_members',
            'members_check')
SHP_NUMBERS = ('promoter_shares', 'total_shares', 'promoter_pledged_shares', 'promoter_encumbered_shares',
               'promoter_pledge_pct', 'promoter_encumbered_pct', 'promoter_holding_pct', 'public_holding_pct',
               'employee_trust_pct', 'promoter_members')



def _units(name: str, clean: pd.DataFrame, stats: dict, report: dict) -> None:
    """Percent columns in one unit and in range (insiders_clean/units, C5, 13 Nov 2026): counted, nothing changed."""
    from insiders_clean import units
    found = units.check(clean)
    if found:
        stats['pct_check'] = found
        report['notes'].append(f'{name}: percent columns out of unit or range: ' + ', '.join(
            f"{c} ({v['out_of_range']} out of range{', looks like fractions' if v['looks_like_fractions'] else ''})"
            for c, v in found.items()))

def _category_cols():
    """NSE's investor-type columns and their parser (imported late: run_daily reads scripts/)."""
    from collectors.nse_events.run_daily import CATEGORY_COLS, CATEGORY_VALUES, _set_categories
    return CATEGORY_COLS, CATEGORY_VALUES, _set_categories


def prefix(stream):
    return f'archive/bse_events/{stream}/'


def progress_key(stream):
    return f'archive/_backfill/bse_{stream}.json'


def months(a: date, b: date) -> list[tuple[date, date]]:
    out, cur = [], a
    while cur <= b:
        nxt = date(cur.year + (cur.month == 12), cur.month % 12 + 1, 1)
        out.append((cur, min(nxt - timedelta(days=1), b)))
        cur = nxt
    return out


def pieces(a: date, b: date, days: int, shift: int = 0) -> list[tuple[date, date]]:
    out, cur = [], a
    if shift:
        first = min(a + timedelta(days=shift - 1), b)
        out.append((a, first))
        cur = first + timedelta(days=1)
    while cur <= b:
        end = min(cur + timedelta(days=days - 1), b)
        out.append((cur, end))
        cur = end + timedelta(days=1)
    return out


def sast_window(bse: BSEClient, a: date, b: date, stats: dict) -> list[dict]:
    """Every SAST row BSE gives for [a, b], over three tilings (see above)."""
    rows, seen_days = {}, set()

    def get(x, y, split):
        got = bse.sast(x, y)
        stats['calls'] = stats.get('calls', 0) + 1
        if got or x == y or not split:
            if not got and x == y:
                stats['empty_single_days'] = stats.get('empty_single_days', 0) + 1
            return got
        stats['split_on_empty'] = stats.get('split_on_empty', 0) + 1
        mid = x + timedelta(days=(y - x).days // 2)
        return get(x, mid, split) + get(mid + timedelta(days=1), y, split)

    # Only the 7-day tiling is split (a split costs calls on days that are
    # really empty); the whole window and the shifted tiling are one call a piece.
    tilings = [([(a, b)], False), (pieces(a, b, TILE_DAYS), True)]
    if (b - a).days >= TILE_SHIFT:
        tilings.append((pieces(a, b, TILE_DAYS, TILE_SHIFT), False))
    variants: dict = {}   # every distinct row (21 Nov 2026: a repeat that differs outside the id is archived too)
    for tiling, split in tilings:
        for x, y in tiling:
            for r in get(x, y, split):
                rows[parsers.sast_event_id(r)] = r
                variants.setdefault(json.dumps(r, sort_keys=True, default=str), r)
    for r in rows.values():
        d = pd.to_datetime(str(r.get('Acquisition_date') or '')[:10], format='%d/%m/%Y', errors='coerce')
        if pd.notna(d):
            seen_days.add(d.date())
    stats.setdefault('weekdays_without_rows', []).extend(
        (a + timedelta(days=i)).isoformat() for i in range((b - a).days + 1)
        if (a + timedelta(days=i)).weekday() < 5 and (a + timedelta(days=i)) not in seen_days)
    # The row kept per disclosure first (the last one read, as before; parse_sast keeps the first of an event_id),
    # then the other distinct rows of the same disclosures, which parse_sast(keep_all=True) archives as repeats.
    winners = {json.dumps(r, sort_keys=True, default=str) for r in rows.values()}
    return list(rows.values()) + [r for k, r in variants.items() if k not in winners]


def meetings_window(bse: BSEClient, a: date, b: date, stats: dict) -> dict:
    """Every board meeting BSE gives for [a, b]: the whole window and its
    MEETING_PIECE_DAYS pieces, rows united (a row is the same row when every
    field is). One call can leave rows out: on 22 Oct 2026 October 2026 asked
    as one month answered 892 meetings twice, its two halves 309 + 607 = 916,
    and 22 Sep - 21 Dec in one call held the same 916 October meetings; the 24
    missing were recent listings (scrip codes 5449xx). The report counts rows
    that only one of the two readings had."""
    readings = [[(a, b)]]
    if (b - a).days >= MEETING_PIECE_DAYS:
        readings.append(pieces(a, b, MEETING_PIECE_DAYS))
    seen: list[dict] = [{}, {}]
    for n, tiling in enumerate(readings):
        for x, y in tiling:
            got = bse.board_meetings(x, y)
            stats['calls'] = stats.get('calls', 0) + 1
            for table in ('Table', 'Table1'):
                for r in got[table]:
                    seen[n][(table, json.dumps(r, sort_keys=True, default=str))] = r
    if len(readings) > 1:
        whole, parts = set(seen[0]), set(seen[1])
        stats['rows_only_in_whole_window'] = stats.get('rows_only_in_whole_window', 0) + len(whole - parts)
        stats['rows_only_in_pieces'] = stats.get('rows_only_in_pieces', 0) + len(parts - whole)
    rows = {**seen[0], **seen[1]}
    return {t: [r for (table, _), r in rows.items() if table == t] for t in ('Table', 'Table1')}


def fetch(bse: BSEClient, stream: str, a: date, b: date, stats: dict) -> pd.DataFrame:
    """Every row of the window, kept or not (the archive holds them all, `kept` / `drop_reason`; the clean step
    reads the kept ones: insiders_clean/archive.clean_view). `fetched` counts kept rows, as before;
    `archived_not_kept` the others, by reason."""
    if stream == 'sast':
        frame, extra = parsers.parse_sast(sast_window(bse, a, b, stats), keep_all=True)
        for reg, n in extra['dropped_other_regulations'].items():
            d = stats.setdefault('dropped_other_regulations', {})
            d[reg] = d.get(reg, 0) + n
    elif stream == 'meetings':
        frame, counts = parsers.parse_board_meetings(meetings_window(bse, a, b, stats), keep_all=True)
        for k, n in counts.items():
            stats[k] = stats.get(k, 0) + n
    else:
        frame, dropped = parsers.parse_actions(bse.actions(a, b), keep_all=True)
        stats['calls'] = stats.get('calls', 0) + 1
        stats['dropped_other_purposes'] = stats.get('dropped_other_purposes', 0) + dropped
    kept = archive.kept_mask(frame)
    stats['fetched'] = stats.get('fetched', 0) + int(kept.sum())
    if (~kept).any():
        d = stats.setdefault('archived_not_kept', {})
        for reason, n in frame.loc[~kept, archive.DROP_REASON].value_counts().items():
            d[reason] = d.get(reason, 0) + int(n)
    return frame


def _holding_pcts(rows: pd.DataFrame, i, got: dict) -> None:
    """Promoter, public and employee-trust % as NSE's listing gives them: of
    SEBI's base (total less shares under depository receipts,
    `pct_base_shares`), to 4 decimals. BSE's list has no holdings, so they
    come from the XBRL; when the investor types could not be read the base is
    the total."""
    base = pd.to_numeric(pd.Series([rows.at[i, 'pct_base_shares']]), errors='coerce').iloc[0]
    if pd.isna(base) or base <= 0:
        base = got['total_shares']
    rows.at[i, 'promoter_holding_pct'] = round(got['promoter_shares'] / base * 100, 4)
    public = got.get('public_shares')
    rows.at[i, 'public_holding_pct'] = None if public is None else round(public / base * 100, 4)
    trust = pd.to_numeric(pd.Series([rows.at[i, 'non_public_other_pct']]), errors='coerce').iloc[0]
    rows.at[i, 'employee_trust_pct'] = None if pd.isna(trust) else float(trust)


def _left(df: pd.DataFrame) -> pd.Series:
    """Rows archived as left to NSE (`left_to_nse` set); archive rows from before the column all False."""
    if 'left_to_nse' not in df:
        return pd.Series(False, index=df.index)
    return df['left_to_nse'].notna()


def _read(prev: pd.DataFrame | None, eid) -> bool:
    """Parsed before, investor types included (ok or failed): carried over, not read again."""
    if prev is None or eid not in prev.index or str(prev.at[eid, 'xbrl_status']) != 'ok':
        return False
    if 'categories_status' not in prev.columns:
        return False
    c = prev.at[eid, 'categories_status']
    return isinstance(c, str) and (c == 'ok' or c.startswith('failed'))


def fetch_xbrls(bse, todo: list, workers: int | None = None, client_factory=None) -> dict:
    """{row index: ('ok', body) | ('failed', exc) | ('blocked', exc)} for `todo` [(index, url, covers)]. A real
    BSEClient with XBRL_WORKERS > 1 is helped by that many clients side by side (same raw store); anything else
    (a test double) is asked one file at a time, in order. After a refusal nothing more is asked (those files are
    missing from the answer: still pending)."""
    workers = XBRL_WORKERS if workers is None else workers
    if client_factory is None and isinstance(bse, BSEClient) and workers > 1:
        client_factory = lambda: BSEClient(raw=bse.raw, pace=XBRL_WORKER_PACE, allow_in_page=False)  # noqa: E731
    out, stop = {}, threading.Event()

    def one(client, item):
        i, url, covers = item
        if stop.is_set():
            return
        try:
            out[i] = ('ok', client.shareholding_xbrl(url, covers))
        except Blocked as exc:
            out[i] = ('blocked', exc)
            stop.set()
        except Failed as exc:
            out[i] = ('failed', exc)

    if client_factory is None or workers <= 1 or len(todo) <= 1:
        for item in todo:
            one(bse, item)
        return out
    clients = [client_factory() for _ in range(workers)]
    try:
        def lane(w):
            for item in todo[w::workers]:
                if stop.is_set():
                    break
                one(clients[w], item)
        with ThreadPoolExecutor(workers) as pool:
            list(pool.map(lane, range(workers)))
    finally:
        for c in clients:
            c.close()
    return out


GAP_DAYS = 10   # a quarter NSE's table lacks is read from BSE once BSE's filing is this old: NSE's own is usually in by then


def nse_gaps(nse: pd.DataFrame | None) -> dict:
    """What NSE's shareholding table has no figures for, as {'unread': (ISIN, quarter) pairs whose file is missing or refused at NSE,
    'held': every pair it lists}. NSE lists Canara Bank Dec 2025, Five-Star Mar 2026, Tube Investments Jun 2026 and nine more with no
    file, and has no line at all for some quarters of companies it does list (Tanfac, Mafatlal, Sep 2026): BSE's filing is read
    (28 Dec 2026)."""
    if nse is None or not {'isin', 'quarter_end', 'xbrl_status'} <= set(nse.columns):
        return {}
    d = nse[nse['isin'].notna()]
    return {'unread': set(_quarters(d[bse_events.no_file(d)])), 'held': set(_quarters(d))}


def _quarters(d: pd.DataFrame) -> list:
    return list(zip(d['isin'].astype(str), pd.to_datetime(d['quarter_end'], errors='coerce').dt.strftime('%Y-%m-%d')))


def _in_gap(rows: pd.DataFrame, gaps: dict) -> pd.Series:
    if not gaps or 'isin' not in rows or rows.empty:
        return pd.Series(False, index=rows.index)
    q = pd.to_datetime(rows['quarter_end'], errors='coerce')
    old = pd.to_datetime(rows['submission_date'], errors='coerce') < pd.Timestamp.now() - pd.Timedelta(days=GAP_DAYS)
    late = (old & q.dt.is_quarter_end).fillna(False)
    return pd.Series([k in gaps['unread'] or (bool(w) and k not in gaps['held']) for k, w in zip(_quarters(rows), late)],
                     index=rows.index, dtype=bool)


def shareholding_xbrl(bse: BSEClient, rows: pd.DataFrame, known: pd.DataFrame | None, stats: dict,
                      max_xbrl: int, members: list, run_date: str,
                      nse_isins: frozenset = frozenset(), workers: int | None = None,
                      holders: list | None = None, gaps: dict | None = None) -> tuple[pd.DataFrame, bool]:
    """(rows with their XBRL facts, refused). Facts already parsed are carried
    over; archive rows still `pending` are retried even when tonight's list no
    longer holds them (unless NSE's shareholding table has the company by
    then: status `on_nse`, not read). Only the newest submission of a
    company's quarter is read (others `superseded`), newest quarter first, at
    most max_xbrl. A filing parsed without the investor types is read again."""
    category_cols, category_values, set_categories = _category_cols()
    facts_cols = SHP_BASE + category_cols
    rows = rows.copy()
    prev = known.set_index('event_id') if known is not None and not known.empty else None
    if prev is not None and 'xbrl_status' in known:
        retry = known[known['xbrl_status'].astype('string').eq('pending').fillna(False)
                      & ~known['event_id'].isin(rows['event_id'])]
        rows = pd.concat([rows, retry[[c for c in retry.columns if c in rows.columns or c in facts_cols]]],
                         ignore_index=True)
    for c in facts_cols:
        rows[c] = rows[c].astype(object) if c in rows else None
    rows['left_to_nse'] = (rows['left_to_nse'] if 'left_to_nse' in rows else pd.Series(None, index=rows.index)
                           ).astype(object).where(lambda x: x.notna(), None)
    ids = ['event_id', 'bse_code', 'quarter_end', 'submission_date']
    # a filing left to NSE takes no part in which submission of a company's quarter is the newest one read here
    every = pd.concat([rows.loc[rows['left_to_nse'].isna(), ids]]
                      + ([known.loc[~_left(known), ids]] if prev is not None else []), ignore_index=True)
    every['submission_date'] = pd.to_datetime(every['submission_date'], errors='coerce')
    newest = set(every.sort_values('submission_date', kind='stable')
                      .drop_duplicates(['bse_code', 'quarter_end'], keep='last')['event_id'])
    fetched, blocked = 0, False
    order = rows.assign(_q=pd.to_datetime(rows['quarter_end'], errors='coerce'),
                        _s=pd.to_datetime(rows['submission_date'], errors='coerce'))

    def mark(i, status):
        for c in ('xbrl_status', 'members_status', 'categories_status'):
            rows.at[i, c] = status

    gap = _in_gap(rows, gaps)
    todo = []   # (row index, url, covers), in the order they are read
    for i, r in order.sort_values(['_q', '_s'], ascending=False, kind='stable').iterrows():
        eid = r['event_id']
        if isinstance(r['left_to_nse'], str):   # NSE's: not read; what was read before NSE had it is kept as it was
            was = str(prev.at[eid, 'xbrl_status']) if prev is not None and eid in prev.index else 'pending'
            if was in ('pending', 'None', 'nan', '<NA>'):
                rows.at[i, 'xbrl_status'] = 'on_nse'
            else:
                for c in facts_cols:
                    if c in prev.columns:
                        rows.at[i, c] = prev.at[eid, c]
            continue
        if _read(prev, eid):
            for c in facts_cols:
                if c in prev.columns:
                    rows.at[i, c] = prev.at[eid, c]
            continue
        if isinstance(r.get('isin'), str) and r['isin'] in nse_isins and not gap[i]:
            rows.at[i, 'xbrl_status'] = 'on_nse'
            continue
        if not isinstance(r['xbrl_url'], str) or not r['xbrl_url']:
            mark(i, 'no_xbrl')
            continue
        if eid not in newest:
            rows.at[i, 'xbrl_status'] = 'superseded'
            continue
        if pd.notna(r['_q']) and r['_q'] < SHP_FIRST_QUARTER:
            mark(i, 'before_window')
            continue
        if len(todo) >= max_xbrl:
            mark(i, 'pending')
            continue
        todo.append((i, r['xbrl_url'], {'bse_code': r['bse_code'], 'quarter_end': str(r['quarter_end'])[:10]}))
    got_files = fetch_xbrls(bse, todo, workers)
    for i, url, covers in todo:
        res = got_files.get(i)
        if res is None:   # not asked: another file was refused first
            mark(i, 'pending')
            continue
        fetched += 1
        kind, val = res
        if kind == 'blocked':
            mark(i, 'pending')
            if not blocked:
                stats['stopped_at'] = {'chunk': f'xbrl {covers["bse_code"]}', 'reason': str(val)}
            blocked = True
            continue
        if kind == 'failed':   # one bad file must not stop the rest (a 404 is Missing)
            mark(i, f'failed: {type(val).__name__}')
            rows.at[i, 'xbrl_error'] = str(val)[:120]
            continue
        body = val
        facts = parsers.ixbrl_facts(body.decode('utf-8', errors='replace'))
        set_categories(rows, i, facts)
        try:
            got = nse_parsers.parse_shp_xbrl(facts)
            for k in SHP_BASE:
                if k in got:
                    rows.at[i, k] = got[k]
            _holding_pcts(rows, i, got)
            rows.at[i, 'xbrl_status'], rows.at[i, 'xbrl_error'] = 'ok', None
        except ValueError as exc:
            rows.at[i, 'xbrl_status'], rows.at[i, 'xbrl_error'] = 'failed: ValueError', str(exc)[:120]
        found, check = nse_parsers.parse_shp_members(facts)
        rows.at[i, 'members_status'], rows.at[i, 'promoter_members'] = 'ok', check['members']
        rows.at[i, 'members_check'] = check['check']
        members.append(promoter_group.member_rows(found, rows.loc[i].to_dict(), check['check'],
                                                  hashlib.sha256(body).hexdigest(), run_date))
        if holders is not None:
            add_holders(holders, facts, rows.loc[i].to_dict(), hashlib.sha256(body).hexdigest(), run_date, stats)
    for c in SHP_NUMBERS + category_values:
        rows[c] = pd.to_numeric(rows[c], errors='coerce')
    for c in category_cols[:3]:
        rows[c] = rows[c].astype('string')
    rows['no_promoter_group'] = rows['no_promoter_group'].astype('boolean')
    status = rows['xbrl_status'].astype(str).str.split(':').str[0]
    cstatus = rows['categories_status'].astype('string').fillna('not read').str.split(':').str[0]
    stats.update(xbrl_fetched=fetched, xbrl_status={k: int(v) for k, v in status.value_counts().items()},
                 categories_status={k: int(v) for k, v in cstatus.value_counts().items()})
    return rows, blocked


def add_holders(holders: list, facts: str, filing: dict, sha: str | None, run_date: str, stats: dict) -> None:
    """The public holders over 1% of one filing's facts (parsers.ixbrl_facts), as rows with the filing's identity,
    appended to `holders`; the parse check counted in stats['public_holders_parse'], never fatal (as NSE's)."""
    counts = stats.setdefault('public_holders_parse', {})
    try:
        found, check = nse_parsers.parse_shp_public_holders(facts)
    except Exception as exc:  # noqa: BLE001 -- one bad filing must not cost the rest
        key = f'failed: {type(exc).__name__}'
        counts[key] = counts.get(key, 0) + 1
        return
    counts[check['check']] = counts.get(check['check'], 0) + 1
    for section, n in check['unmapped'].items():   # named in a section the parser does not read: said, not guessed
        u = stats.setdefault('public_holders_unmapped', {})
        u[section] = u.get(section, 0) + n
    holders.append(public_holders.holder_rows(found, filing, check['check'], sha, run_date))


def holders_from_raw(store, stats: dict, run_date: str, workers: int = 16) -> list:
    """Public holders of every archived filing read here (xbrl_status ok, not left to NSE) whose XBRL is kept in
    raw_v2/bse/shareholding_xbrl/: no BSE call. A fetch record is matched to the filing by its URL (the newest
    record of a URL); its blob is un-gzipped and its SHA-256 checked against the record before it is read.
    Counts in stats['holders_from_raw']."""
    arch = store.whole('shareholding')
    counts = {'filings_read_here': 0, 'with_raw': 0, 'raw_missing': 0, 'raw_hash_mismatch': 0, 'no_raw_record': 0}
    stats['holders_from_raw'] = counts
    if arch is None or arch.empty:
        return []
    ok = arch['xbrl_status'].astype('string').eq('ok').fillna(False) & ~_left(arch)
    todo = arch[ok & arch['xbrl_url'].notna()].drop_duplicates('event_id')
    counts['filings_read_here'] = int(len(todo))
    keys = [k for k in store.cw.list_keys(store.r2, SHP_XBRL_RAW) if k.endswith('.json')]
    with ThreadPoolExecutor(workers) as ex:
        records = list(ex.map(lambda k: json.loads(store.cw.get(store.r2, k) or b'{}'), keys))
    newest: dict[str, dict] = {}
    for rec in records:
        url = rec.get('url')
        if url and rec.get('blob_key') and str(rec.get('fetched_at_utc', '')) >= str(newest.get(url, {}).get('fetched_at_utc', '')):
            newest[url] = rec
    counts['raw_records'] = len(keys)

    def body_of(rec):
        import gzip

        from insiders_clean import raw_store
        blob = store.cw.get_blob(store.r2, rec['blob_key'])
        if blob is None:
            return 'raw_missing', None
        params = rec.get('params') or {}
        data = gzip.decompress(blob) if params.get('stored_as') == 'gzip' else blob
        want = params.get('sha256_as_sent')
        if want and raw_store.sha256_hex(data) != want:
            return 'raw_hash_mismatch', None
        return 'ok', data

    rows = [r for r in todo.to_dict('records')]
    have = [r for r in rows if r['xbrl_url'] in newest]
    counts['no_raw_record'] = len(rows) - len(have)
    with ThreadPoolExecutor(workers) as ex:
        bodies = list(ex.map(lambda r: body_of(newest[r['xbrl_url']]), have))
    holders: list = []
    for r, (state, body) in zip(have, bodies):
        if state != 'ok':
            counts[state] += 1
            continue
        counts['with_raw'] += 1
        add_holders(holders, parsers.ixbrl_facts(body.decode('utf-8', errors='replace')), r,
                    (newest[r['xbrl_url']].get('params') or {}).get('sha256_as_sent'), run_date, stats)
    frames = [h for h in holders if h is not None and not h.empty]
    counts['holders_found'] = int(sum(len(h) for h in frames))
    counts['companies_with_a_holder'] = int(pd.concat(frames)['symbol'].nunique()) if frames else 0
    return holders


def by_code(batch: pd.DataFrame) -> pd.DataFrame:
    """A batch with BSE's scrip code as `symbol` in every row, read from the filing's own number (`543831:131.01`) where the batch carries
    the short name: Bright Outdoor's September 2026 filing stood twice, once under each, and its holders were summed (29 Dec 2026)."""
    if batch is None or batch.empty or not {'symbol', 'record_id'} <= set(batch.columns):
        return batch
    code = batch['record_id'].astype(str).str.extract(r'^(\d{6}):')[0]
    return batch.assign(symbol=code.where(code.notna(), batch['symbol']).astype(str))


def write_public_holders(store, batch: list, master, now: datetime, nse_isins: frozenset = frozenset(), nse: pd.DataFrame | None = None) -> dict:
    """Public holders parsed tonight -> a new write-once batch file, then clean/current/bse_public_holders.parquet
    rebuilt from every batch: one holder list per company and quarter (public_holders.clean_holders), the identity
    from the security master as for the promoter group, and a quarter NSE's shareholding table now holds left out
    (NSE's filing wins, as for the shareholding table itself)."""
    frames = [b for b in batch if b is not None and not b.empty]
    entry = {'filings_parsed': len(batch), 'holders_parsed': int(sum(len(b) for b in frames))}
    if frames:
        key = f'{HOLDER_BATCHES}batch={now:%Y-%m-%dT%H%M%S}.parquet'
        if store.cw.get(store.r2, key) is None:
            store.cw.put_parquet(store.r2, key, pd.concat(frames, ignore_index=True))
            entry['batch_written'] = key
    keys = sorted(k for k in store.cw.list_keys(store.r2, HOLDER_BATCHES) if k.endswith('.parquet'))
    if not keys:
        return entry
    table, counts = public_holders.clean_holders([by_code(store.cw.read_parquet(store.r2, k)) for k in keys])
    entry.update(batches=len(keys), **counts)
    if not table.empty:
        table = bse_events.add_identity(table.assign(bse_code=table['symbol'].astype(str)), master)
        on_nse = table['isin'].isin(nse_isins) if nse is None or not nse_isins else bse_events.left_to_nse(table, nse)
        entry['left_to_nse'] = int(on_nse.sum())
        table = table[~on_nse].reset_index(drop=True)
        table['isin'] = table['isin'].astype('string')
        table['exchange'] = 'bse'
        store.cw.put_parquet(store.r2, 'clean/current/bse_public_holders.parquet', table)
        entry['rows_written'] = int(len(table))
    return entry


def listed_from_raw(store) -> tuple[pd.DataFrame, dict]:
    """Every filing in every shareholding list kept in raw_v2/bse/shareholding_filings/ (no BSE call), parsed as
    the run parses tonight's list, one row an event_id (the latest list's copy). Raw is only read. (rows, counts)."""
    from insiders_clean import raw_store
    counts = {'fetch_records': 0, 'lists_read': 0, 'records_not_200': 0, 'records_content_check': 0,
              'blobs_missing': 0, 'blobs_unreadable': 0, 'rows_in_lists': 0}
    recs = []
    for key in sorted(k for k in store.cw.list_keys(store.r2, SHP_LIST_RAW) if k.endswith('.json')):
        counts['fetch_records'] += 1
        body = store.cw.get(store.r2, key)
        rec = json.loads(body) if body else {}
        if int(rec.get('http_status') or 0) != 200:
            counts['records_not_200'] += 1
        elif rec.get('content_check'):
            counts['records_content_check'] += 1
        elif rec.get('blob_key'):
            recs.append(rec)
    seen, frames = set(), []
    for rec in sorted(recs, key=lambda r: str(r.get('fetched_at_utc') or '')):
        if rec['blob_key'] in seen:
            continue
        seen.add(rec['blob_key'])
        body = raw_store.read_blob(lambda k: store.cw.get(store.r2, k), rec['blob_key'])
        if body is None:
            counts['blobs_missing'] += 1
            continue
        try:
            payload = json.loads(body.decode('utf-8', errors='replace'))
        except ValueError:
            counts['blobs_unreadable'] += 1
            continue
        rows = payload.get('Table') if isinstance(payload, dict) else payload
        if not isinstance(rows, list):   # as the client's _json: an answer without a row list is not a list
            counts['blobs_unreadable'] += 1
            continue
        counts['lists_read'] += 1
        counts['rows_in_lists'] += len(rows)
        frames.append(parsers.parse_shareholding_listing(rows))
    frames = [f for f in frames if not f.empty]
    if not frames:
        return parsers.parse_shareholding_listing([]), counts
    out = pd.concat(frames, ignore_index=True).drop_duplicates('event_id', keep='last').reset_index(drop=True)
    counts['filings'] = len(out)
    return out, counts


def shareholding(store, bse: BSEClient, master, flag: int, max_xbrl: int, stats: dict, run_date: str,
                 members: list, nse_isins: frozenset = frozenset(), from_raw: bool = False,
                 holders: list | None = None, gaps: dict | None = None) -> tuple[pd.DataFrame, bool]:
    """BSE's filings list for the period `flag`, BSE-only companies kept (with
    a master; a dry run keeps all), their XBRL read. (rows, refused). A
    company is left to NSE's collector when its ISIN is in NSE's shareholding
    table (`isin_in_nse_table_skipped`, or `dual_listed_skipped` when it has an
    NSE symbol). An NSE-listed company NSE's list does not carry is read here
    (`dual_listed_kept`): NSE's corporate-share-holdings-master gives no row for
    574 companies of the universe, Abbott India and MCX among them (audit
    22 Oct: symbol=ABBOTINDIA answers 0 rows). Without NSE's table, an NSE
    symbol alone leaves a company to NSE, as before.

    `from_raw`: no list is asked for; the filings are every list kept in raw_v2
    (listed_from_raw), those already in the archive left as they are (the
    backfill of the filings left out before 21 Nov 2026)."""
    known = store.whole('shareholding') if store is not None else None
    if from_raw:
        listing, stats['from_raw'] = listed_from_raw(store)
        if known is not None and not listing.empty:
            stats['from_raw']['already_in_archive'] = int(listing['event_id'].isin(known['event_id']).sum())
            listing = listing[~listing['event_id'].isin(known['event_id'])].reset_index(drop=True)
        stats['listed'] = len(listing)
    else:
        listing = parsers.parse_shareholding_listing(bse.shareholding_filings(flag))
        stats.update(calls=stats.get('calls', 0) + 1, listed=len(listing))
    if master is not None and not listing.empty:
        listing = bse_events.add_identity(listing, master)
        nse = listing['nse_symbol'].notna()
        in_table = listing['isin'].isin(nse_isins)
        skip = in_table if nse_isins else nse
        if gaps:   # NSE has the filing and no figures in it
            stats['read_for_an_nse_gap'] = int((skip & _in_gap(listing, gaps)).sum())
            skip &= ~_in_gap(listing, gaps)
        stats['dual_listed_skipped'] = int((nse & skip).sum())
        stats['isin_in_nse_table_skipped'] = int((~nse & skip).sum())
        stats['dual_listed_kept'] = int((nse & ~skip).sum())
        # Every listed filing is archived (owner, 21 Nov 2026: raw coverage audit found 10,863 of 24,558 listed
        # filings missing from the archive, all left to NSE here before the merge). A company left to NSE is kept
        # with the reason in `left_to_nse` and xbrl_status `on_nse`; its XBRL is not read and the clean step leaves
        # it out as before (bse_events.shareholding_input).
        listing = listing.assign(left_to_nse=None)
        listing['left_to_nse'] = listing['left_to_nse'].astype(object)
        listing.loc[skip, 'left_to_nse'] = LEFT_IN_TABLE if nse_isins else LEFT_NSE_SYMBOL
        stats['archived_left_to_nse'] = int(skip.sum())
    stats['fetched'] = len(listing) - stats.get('archived_left_to_nse', 0)
    return shareholding_xbrl(bse, listing, known, stats, max_xbrl, members, run_date, nse_isins, holders=holders, gaps=gaps)


def write_promoter_group(store, batch: list, master, now: datetime) -> dict:
    """Members parsed tonight -> a new write-once batch file, then
    clean/current/bse_promoter_group.parquet rebuilt from every batch."""
    entry = {'filings_parsed': len(batch), 'members_parsed': int(sum(len(b) for b in batch))}
    rows = [b for b in batch if b is not None and not b.empty]
    if rows:
        key = f'{GROUP_BATCHES}batch={now:%Y-%m-%dT%H%M%S}.parquet'
        if store.cw.get(store.r2, key) is None:
            store.cw.put_parquet(store.r2, key, pd.concat(rows, ignore_index=True))
            entry['batch_written'] = key
    keys = sorted(k for k in store.cw.list_keys(store.r2, GROUP_BATCHES) if k.endswith('.parquet'))
    if not keys:
        return entry
    table, counts = promoter_group.clean_members([store.cw.read_parquet(store.r2, k) for k in keys])
    entry.update(batches=len(keys), **counts)
    if not table.empty:
        table = bse_events.add_identity(table.assign(bse_code=table['symbol'].astype(str)), master)
        store.cw.put_parquet(store.r2, 'clean/current/bse_promoter_group.parquet', table)
    return entry


def year_of(series: pd.Series) -> pd.Series:
    d = pd.to_datetime(series, errors='coerce')
    return d.dt.year.map(lambda y: f'year={int(y)}' if pd.notna(y) else 'year=unknown')


class Store:
    """The archive and clean tables in R2 (functions from scripts/clean_writer.py)."""

    def __init__(self, r2):
        import clean_writer as cw
        self.r2, self.cw = r2, cw

    def merge(self, stream, new: pd.DataFrame, run_date: str) -> tuple[int, list]:
        added, parts = 0, []
        if new is None or new.empty:
            return 0, parts
        for part, rows in new.groupby(year_of(new[DATE_COLUMN[stream]])):
            key = f'{prefix(stream)}{part}.parquet'
            merged, n = archive.merge(self.cw.read_parquet(self.r2, key), rows, run_date, key='event_id')
            self.cw.put_parquet(self.r2, key, merged)
            added += n
            parts.append(part)
        return added, parts

    def whole(self, stream) -> pd.DataFrame | None:
        keys = sorted(k for k in self.cw.list_keys(self.r2, prefix(stream)) if k.endswith('.parquet'))
        frames = [f for f in (self.cw.read_parquet(self.r2, k) for k in keys) if f is not None and not f.empty]
        return pd.concat(frames, ignore_index=True) if frames else None

    def json(self, key):
        body = self.cw.get(self.r2, key)
        return json.loads(body) if body else None

    def put_json(self, key, obj):
        self.cw.put(self.r2, key, json.dumps(obj, indent=2, default=str).encode(), 'application/json')


SAST_LATE_DAYS = 75
EMPTY_NOTE_DAYS = 7   # a nightly window this long with no row is said in the notes (C4)


def run(store: Store | None, bse: BSEClient, today: date, streams=STREAMS, start: date | None = None,
        end: date | None = None, days: int = NIGHTLY_DAYS, redo: bool = False, master=None, log=print,
        max_xbrl: int = MAX_XBRL_PER_RUN, now: datetime | None = None, shp_from_raw: bool = False,
        holders_from_raw_only: bool = False) -> dict:
    """History when `start` is given (month by month, resumable), else the
    nightly window. `store` None = dry run (fetch and count only).
    `shp_from_raw`: shareholding's filings come from the lists kept in raw_v2
    instead of BSE (shareholding(from_raw=True))."""
    run_date = today.isoformat()
    history = start is not None
    a, b = (start, end or today) if history else (today - timedelta(days=days), today)
    report = {'run_date': run_date, 'mode': 'history' if history else 'nightly', 'window': [a.isoformat(), b.isoformat()],
              'streams': {}, 'notes': [], 'dry_run': store is None}
    blocked = False
    masters = [master]

    def get_master():
        if masters[0] is None and store is not None:
            masters[0] = _master(store, run_date, report['notes'])
        return masters[0]

    for stream in streams:
        stats = report['streams'].setdefault(stream, {'chunks_done': 0, 'chunks_skipped_done': 0, 'added': 0, 'errors': []})
        if stream == 'shareholding':
            blocked = run_shareholding(store, bse, get_master, history, max_xbrl, stats, report, run_date, now, blocked,
                                       shp_from_raw, holders_from_raw_only)
            continue
        progress = (store.json(progress_key(stream)) if store and history else None) or {'stream': stream, 'chunks': {}}
        done = {} if redo or not history else progress['chunks']
        last = b + timedelta(days=AHEAD_DAYS) if stream in ('meetings', 'actions') and end is None and not (stream == 'actions' and history) else b
        # BSE keys Reg 29 filings in by hand, three to five weeks late (27 Dec 2026: none yet for 14-18 Dec, 60 October rows
        # had come after our last look): once a week the nightly looks further back
        first = min(a, today - timedelta(days=SAST_LATE_DAYS)) if stream == 'sast' and today.weekday() == 4 else a
        for x, y in (months(a, last) if history else [(first, last)]):
            key = f'{x.isoformat()}..{y.isoformat()}'
            if blocked:
                break
            if key in done:
                stats['chunks_skipped_done'] += 1
                continue
            try:
                frame = fetch(bse, stream, x, y, stats)
            except Blocked as exc:
                blocked = True
                stats['stopped_at'] = {'chunk': key, 'reason': str(exc)}
                report['notes'].append(f'{stream}: BSE refused ({exc}); no further BSE calls this run')
                break
            except Failed as exc:
                stats['errors'].append({'chunk': key, 'error': str(exc)})
                continue
            if stream == 'actions' and not history:   # what is announced and not yet due has its own table: prices and past actions never see it
                frame, coming = archive.not_yet(frame, today)
                stats['announced_ahead'] = len(coming)
                if store is not None:
                    body = store.cw.get(store.r2, 'clean/current/coming_actions.parquet')
                    due = bse_events.clean(coming, get_master(), pd.read_parquet(io.BytesIO(body)) if body else None, stream)[0]
                    store.cw.put_parquet(store.r2, 'clean/current/bse_coming_actions.parquet', due)
            added, parts = store.merge(stream, frame, run_date) if store else (0, [])
            stats['added'] += added
            stats['chunks_done'] += 1
            log(f'  {stream} {key}: {len(frame)} rows, {added} new')
            if store and history:
                progress['chunks'][key] = {'rows': len(frame), 'added': added, 'partitions': parts, 'done_at': run_date}
                progress['updated'] = datetime.now(timezone.utc).isoformat()
                store.put_json(progress_key(stream), progress)
        if (not history and not blocked and not stats['errors'] and stats.get('fetched', 0) == 0
                and (b - a).days >= EMPTY_NOTE_DAYS and stream != 'meetings'):
            # Empty is not "nothing happened" (synthesis C4: BSE SAST answered [] for a week while NSE listed 30 Reg 29
            # filings): said in the notes, not assumed (14 Nov 2026)
            stats['empty_unconfirmed'] = True
            report['notes'].append(f'{stream}: BSE returned no rows for {a.isoformat()}..{b.isoformat()}; empty, not confirmed as no events')
        if store is None:
            continue
        arch = store.whole(stream)
        stats['archive_rows'] = 0 if arch is None else len(arch)
        if arch is None or arch.empty:
            continue
        nse_body = store.cw.get(store.r2, NSE_TABLE[stream])
        nse = pd.read_parquet(io.BytesIO(nse_body)) if nse_body else None
        if nse is None:
            report['notes'].append(f'{stream}: no NSE table to link against; every BSE row counts as BSE-only')
        clean, counts = bse_events.clean(arch, get_master(), nse, stream)
        stats['clean'] = counts
        if stream == 'actions':   # ratio and price of a rights issue, from the company's listing filing (27 Dec 2026)
            try:
                terms = store.cw.read_parquet(store.r2, rights.KEY) if blocked else rights.update(store, bse, run_date, stats)
            except Exception as exc:  # noqa: BLE001 -- never costs the actions table
                report['notes'].append(f'rights terms: not updated ({type(exc).__name__}: {exc})')
                terms = store.cw.read_parquet(store.r2, rights.KEY)
            clean = correct(rights.fill_all(clean, terms, stats), stats)
        if stream == 'sast':   # threshold crossings the depositories report and no filing we hold covers (27 Dec 2026)
            extra = stats['depository'] = {}
            try:
                known = sast_rules.promoters_known(*(store.cw.read_parquet(store.r2, f'clean/current/{t}.parquet') for t in sast_rules.PROMOTER_LISTS))
                trades = depository.update(store, bse, today, get_master(), extra, ask=not blocked, start=a if history else None, promoters=known)
                extra['filings_promoters_named_elsewhere'] = sast_rules.mark_promoters(clean, known)
                more, extra['sast'] = depository_rules.as_sast(trades, list(clean.columns), nse, clean)
                more, extra['held_back'] = sast_rules.hold_back(more)
                more['on_nse'], more['listed_on'] = False, 'bse'
                clean = depository_rules.join(clean, more)
                extra['passed_to_owner'] = sast_rules.passed_to_owner(clean, nse)
            except Exception as exc:  # noqa: BLE001 -- never costs the filings themselves
                blocked = blocked or isinstance(exc, Blocked)
                report['notes'].append(f'depository trades: not updated ({type(exc).__name__}: {exc})')
        _units(f'bse_{stream}', clean, stats, report)
        store.cw.put_parquet(store.r2, f'clean/current/bse_{stream}.parquet', clean)
    if store is not None and 'actions' in streams and not blocked:   # buyback terms and BSE-only pledges (27 Dec 2026)
        for name, work in (('buyback_terms', lambda s: offers.update_buybacks(store, bse, run_date, s)),
                           ('pledges', lambda s: offers.update_pledges(store, bse, today, s))):
            stats = report[name] = {}
            try:
                work(stats)
            except Exception as exc:  # noqa: BLE001 -- extras: never cost the streams above
                report['notes'].append(f'{name}: not updated ({type(exc).__name__}: {exc})')
    report['bse_calls'] = bse.calls
    report['via'] = bse.via
    if store is not None:
        store.put_json(f'clean/reports/bse_events/{run_date}.json', report)
    return report


def run_shareholding(store, bse, get_master, history: bool, max_xbrl: int, stats: dict, report: dict,
                     run_date: str, now: datetime | None, blocked: bool, from_raw: bool = False,
                     holders_from_raw_only: bool = False) -> bool:
    """The shareholding stream (see the module notes). Returns whether BSE
    has refused this run. `holders_from_raw_only`: no BSE call and no
    shareholding change; the public holders of the filings already read, from
    their kept XBRLs (holders_from_raw), then the holders table rebuilt."""
    members: list = []
    holders: list = []
    if holders_from_raw_only:
        if store is None:
            return blocked
        nse_body = store.cw.get(store.r2, NSE_SHAREHOLDING)
        nse = pd.read_parquet(io.BytesIO(nse_body)) if nse_body else None
        nse_isins = frozenset() if nse is None else frozenset(nse['isin'].dropna().astype(str))
        holders = holders_from_raw(store, stats, run_date)
        report['public_holders'] = write_public_holders(store, holders, get_master(),
                                                        now or datetime.now(timezone.utc), nse_isins, nse)
        return blocked
    nse_body = store.cw.get(store.r2, NSE_SHAREHOLDING) if store is not None else None
    nse = pd.read_parquet(io.BytesIO(nse_body)) if nse_body else None
    if store is not None and nse is None:
        report['notes'].append('shareholding: no NSE shareholding table; companies told apart by NSE symbol only')
    nse_isins = frozenset() if nse is None else frozenset(nse['isin'].dropna().astype(str))
    if not blocked:
        try:
            rows, blocked = shareholding(store, bse, get_master(), SHP_FLAG_HISTORY if history else SHP_FLAG_NIGHTLY,
                                         max_xbrl, stats, run_date, members, nse_isins, from_raw and store is not None,
                                         holders=holders, gaps=nse_gaps(nse))
        except Blocked as exc:
            blocked, rows = True, None
            stats['stopped_at'] = {'chunk': 'filings list', 'reason': str(exc)}
        except Failed as exc:
            rows = None
            stats['errors'].append({'chunk': 'filings list', 'error': str(exc)})
        if blocked:
            report['notes'].append(f'shareholding: BSE refused ({stats["stopped_at"]["reason"]}); '
                                   'no further BSE calls this run, unread filings stay pending')
        if store is not None and rows is not None:
            stats['added'] = store.merge('shareholding', rows, run_date)[0]
            stats['chunks_done'] = 1
    if store is None:
        return blocked
    arch = store.whole('shareholding')
    stats['archive_rows'] = 0 if arch is None else len(arch)
    if arch is not None and not arch.empty:
        from collectors.nse_events.run_daily import clean_shareholding, shareholding_coverage
        kept, left = bse_events.shareholding_input(arch)
        clean, counts = bse_events.clean(clean_shareholding(kept), get_master(), nse, 'shareholding')
        stats['clean'] = {**counts, 'listed_left_to_nse_not_read': left}
        if not clean.empty:
            stats['coverage'] = shareholding_coverage(clean)
        _units('bse_shareholding', clean, stats, report)
        store.cw.put_parquet(store.r2, 'clean/current/bse_shareholding.parquet', clean)
    try:  # a failure here must never cost the shareholding table written above
        report['promoter_group'] = write_promoter_group(store, members, get_master(), now or datetime.now(timezone.utc))
    except Exception as exc:  # noqa: BLE001
        report['notes'].append(f'promoter_group: failed ({type(exc).__name__}: {exc})')
    try:  # nor the promoter group's
        report['public_holders'] = write_public_holders(store, holders, get_master(),
                                                        now or datetime.now(timezone.utc), nse_isins, nse)
    except Exception as exc:  # noqa: BLE001
        report['notes'].append(f'public_holders: failed ({type(exc).__name__}: {exc})')
    if stats.get('public_holders_unmapped'):
        report['notes'].append('public_holders: named holders in sections not read: ' + ', '.join(
            f'{k} ({v})' for k, v in stats['public_holders_unmapped'].items()))
    return blocked


def _master(store: Store, run_date: str, notes: list):
    from collectors.nse_events.run_daily import security_master
    return security_master(store.r2, run_date, notes)


def datasets(text: str) -> tuple:
    """'all', or a comma list of STREAMS -> those streams, in STREAMS order."""
    names = {n.strip() for n in text.split(',') if n.strip()}
    if names == {'all'}:
        return STREAMS
    unknown = sorted(names - set(STREAMS))
    if unknown or not names:
        raise argparse.ArgumentTypeError(f'unknown dataset {unknown or text}; use all or ' + ', '.join(STREAMS))
    return tuple(s for s in STREAMS if s in names)


def shp_from_raw_dry_run(store, print=print) -> int:
    """--shp-from-raw --dry-run: the filings of the raw lists the archive lacks, counted; nothing written."""
    listing, counts = listed_from_raw(store)
    known = store.whole('shareholding')
    have = set() if known is None else set(known['event_id'])
    counts['already_in_archive'] = int(listing['event_id'].isin(have).sum())
    counts['would_add'] = int(len(listing) - counts['already_in_archive'])
    print(f'  shareholding from raw (dry run): {json.dumps(counts)}')
    return 0


def holders_from_raw_main(store, dry_run: bool, run_date: str, print=print) -> int:
    """--holders-from-raw: the catch-up for filings read before their holders were (11 Dec 2026). Dry run: counted
    only (the count the owner asked for on 28 Nov: BSE-only companies naming a holder over 1%). No BSE call either
    way."""
    stats: dict = {}
    if dry_run:
        holders_from_raw(store, stats, run_date)
        print(f'  public holders from raw (dry run): {json.dumps(stats, default=str)}')
        return 0
    report = {'run_date': run_date, 'mode': 'holders_from_raw', 'streams': {'shareholding': stats}, 'notes': [], 'bse_calls': 0}
    run_shareholding(store, None, lambda: _master(store, run_date, report['notes']), False, 0, stats, report,
                     run_date, None, False, holders_from_raw_only=True)
    print(f'  public holders from raw: {json.dumps(stats, default=str)}')
    print(f'  written: {json.dumps(report.get("public_holders"), default=str)}')
    store.put_json(f'clean/reports/bse_events/{run_date}-holders.json', report)
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--days', type=int, default=NIGHTLY_DAYS, help='nightly window (ignored with --from)')
    ap.add_argument('--from', dest='start', type=date.fromisoformat, help='history from (month by month)')
    ap.add_argument('--to', dest='end', type=date.fromisoformat, help='history to (default today)')
    ap.add_argument('--dataset', type=datasets, default=STREAMS,
                    help='all, or one or more of ' + ', '.join(STREAMS) + ' separated by commas')
    ap.add_argument('--redo', action='store_true', help='refetch months already marked done')
    ap.add_argument('--dry-run', action='store_true', help='fetch and count; write nothing')
    ap.add_argument('--max-xbrl', type=int, default=MAX_XBRL_PER_RUN, help='shareholding XBRL files to read this run')
    ap.add_argument('--shp-from-raw', action='store_true',
                    help='shareholding: archive every filing of the lists kept in raw_v2 that the archive lacks '
                         '(no list call; XBRLs up to --max-xbrl, 0 = no BSE call at all)')
    ap.add_argument('--holders-from-raw', action='store_true',
                    help='shareholding: public holders over 1%% of the filings already read, from the XBRLs kept in '
                         'raw_v2 (no BSE call); with --dry-run only counted')
    args = ap.parse_args(argv)
    today = datetime.now(IST).date()
    streams = args.dataset
    if args.holders_from_raw:
        if streams != ('shareholding',):
            ap.error('--holders-from-raw needs --dataset shareholding')
        from r2_writer import r2_client
        return holders_from_raw_main(Store(r2_client()), args.dry_run, today.isoformat())
    store, raw = None, None
    if args.shp_from_raw and args.dry_run and streams == ('shareholding',):   # read-only: what the backfill
        # would add, nothing written
        from r2_writer import r2_client
        return shp_from_raw_dry_run(Store(r2_client()))
    if not args.dry_run:
        from r2_writer import r2_client

        from insiders_clean.raw_store import RawStore
        r2 = r2_client()
        store, raw = Store(r2), RawStore(r2, collector='bse_events')
    bse = BSEClient(raw=raw)
    try:
        report = run(store, bse, today, streams, args.start, args.end, args.days, args.redo, max_xbrl=args.max_xbrl,
                     shp_from_raw=args.shp_from_raw)
    finally:
        bse.close()
    for name, s in report['streams'].items():
        print(f'  {name}: {json.dumps(s, default=str)[:1500]}')
    for name in ('buyback_terms', 'pledges'):
        if name in report:
            print(f'  {name}: {json.dumps(report[name], default=str)}')
    for n in report['notes']:
        print(f'  note: {n}')
    print(f'  BSE calls: {report["bse_calls"]} ({report["via"]})')
    return 2 if any(s.get('stopped_at') for s in report['streams'].values()) else 0


if __name__ == '__main__':
    sys.exit(main())
