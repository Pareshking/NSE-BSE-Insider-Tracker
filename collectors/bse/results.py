"""Financial results filed with BSE, read from their XBRL (27 Dec 2026).

    python -m collectors.bse.results                  # nightly: companies that filed lately, then unread files
    python -m collectors.bse.results --max-files 6000 # catch-up; run again until nothing is pending
    python -m collectors.bse.results --dry-run        # who would be asked; writes nothing

NSE's integrated-filing list leaves out the companies that file with BSE only: every BSE-only company, and some that
trade on NSE as well (Abbott India, Kovai Medical). Their pages said "No results read yet". BSE's results page lists each
company's filings with the same integrated-filing XBRL, so NSE's reader (insiders_clean/results.py) reads it as it is.

Who is asked: companies of the study universe (Rs 100 Cr and up, the only ones the site shows) with a BSE code whose
latest quarter NSE's table does not hold. Each company's list is read once, then again when its last due quarter is
still missing (BSE's list is at times an old copy) or BSE's "filed lately" list names it (15 days nightly; a month when the last run is older). Filings from 1 April 2025, when integrated filing
began and where NSE's archive starts. One row per XBRL file: a quarter and its half year are often two lines and one file.

Raw first (raw_v2/bse/results_list, results_xbrl), then archive/bse_events/results/year=YYYY.parquet, then
clean/current/bse_results.parquet, NSE's columns. A period and basis NSE's table holds for the same ISIN is left out
there, so the site reads the two tables as one and no result shows twice.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'scripts'))

from collectors.bse import issues
from collectors.bse.client import HOME, BSEClient, Blocked, Failed, Missing
from insiders_clean import archive, results

IST = timezone(timedelta(hours=5, minutes=30))
PREFIX = 'archive/bse_events/results/'
STATE = 'archive/bse_events/results_state.json'   # {'listed': {bse_code: day}, 'ran': day}
TABLE = 'clean/current/bse_results.parquet'
SINCE = '2025-04-01'
WORKERS = 4                # BSE at most 4 clients (docs/PRODUCT.md)
PACE = (0.3, 0.7)
MAX_FILES = 900
BATCH = 800                # files read between two writes to the archive, so a stopped run keeps its work
ASKS = 4                   # times a list behind on the due quarter is asked for in one run
FILED_WITHIN = 60          # a company has this many days to file a quarter (45, 60 for the last one)
NO_FILE = 'no_xbrl_at_bse'
KINDS = (('Integrated_Finance_Ind_As', 'INDAS'), ('Integrated_Finance_NBFC', 'NBFC_INDAS'), ('IFBanking', 'BANKING'),
         ('IFOtherthan', 'NONINDAS'), ('IFGeneral', 'GI'), ('IFLife', 'LI'))
COLUMNS = [*results.FILING_COLUMNS, 'bse_code']


def kind_of(url) -> str | None:
    name = str(url or '').rsplit('/', 1)[-1]
    return next((k for head, k in KINDS if name.startswith(head)), None)


def link_of(v) -> str | None:
    """The file's address. BSE's list names finance companies' files under NBFCUploadDocument, where they answer 404; its
    own page opens them from IFNBFCUploadDocument (27 Dec 2026)."""
    if not isinstance(v, str) or not v.strip().lower().endswith('.xml'):
        return None
    head, name = v.strip().rsplit('/', 1)
    return '/XBRLFILES/IFNBFCUploadDocument/' + name if name.startswith('Integrated_Finance_NBFC') else f'{head}/{name}'


def readdress(arch: pd.DataFrame | None) -> pd.DataFrame:
    """Archive rows whose file was asked for at an address `link_of` has since corrected and answered 404: the right address, pending
    again (28 Dec 2026: every finance company's results, Bengal & Assam and AK Capital among them, had stayed "no file")."""
    if arch is None or arch.empty:
        return pd.DataFrame(columns=COLUMNS)
    home = HOME.rstrip('/')
    rows = arch[arch['xbrl_status'].eq(NO_FILE) & arch['xbrl_url'].notna()].copy()
    right = rows['xbrl_url'].map(lambda u: home + (link_of(u[len(home):]) or '') if str(u).startswith(home) else u)
    rows = rows[right.ne(rows['xbrl_url']) & right.ne(home)].copy()
    rows['xbrl_url'], rows['xbrl_status'] = right[rows.index], 'pending'
    return rows


def filing_rows(rows: list[dict], code: str) -> pd.DataFrame:
    """One row per XBRL file of BSE's list for one company, from SINCE on."""
    out = {}
    for r in rows or []:
        filed, revised = (pd.to_datetime(r.get(c), errors='coerce') for c in ('Filing_Date_Time', 'Revised_Date_Time'))
        at = revised if pd.notna(revised) else filed
        if pd.isna(at) or at < pd.Timestamp(SINCE):
            continue
        m = re.match(r'\s*(standalone|consolidated)\s*-\s*([A-Za-z]{3})-(\d{2})', str(r.get('Quarter') or ''), re.I)
        end = pd.to_datetime(f'01-{m.group(2)}-20{m.group(3)}', format='%d-%b-%Y', errors='coerce') if m else pd.NaT
        if pd.isna(end):
            continue
        basis = m.group(1).capitalize()
        link = link_of(r.get('conso_xbrl_link') if basis == 'Consolidated' else r.get('stand_xbrl_link'))
        end = (end + pd.offsets.MonthEnd(0)).date().isoformat()
        eid = f"bse:result:{link.rsplit('/', 1)[-1]}" if link else f'bse:result:{code}:{end}:{basis}'
        at = at.tz_localize(IST)
        if eid in out and out[eid]['broadcast_at'] <= at.isoformat():   # one file on two lines: when it was first made public
            continue
        out[eid] = {'event_id': eid, 'seq_id': eid.split(':', 2)[2], 'symbol': None, 'company': r.get('Companyname') or None,
                    'period_end': end, 'audited': None, 'consolidated': basis, 'revision': r.get('Status') or None,
                    'revised_at': revised.tz_localize(IST).isoformat() if pd.notna(revised) else None,
                    'revision_remark': r.get('Revision_Reason') or None, 'broadcast_at': at.isoformat(),
                    'broadcast_date': at.date().isoformat(), 'kind': kind_of(link),
                    'xbrl_url': HOME.rstrip('/') + link if link else None, 'ixbrl_url': None, 'pdf_url': None, 'xbrl_size': None,
                    'xbrl_status': 'pending' if link else NO_FILE, 'xbrl_json': None, 'bse_code': code}
    # a line without a file beside one with a file for the same period and basis says nothing more
    has = {(v['period_end'], v['consolidated']) for v in out.values() if v['xbrl_url']}
    return pd.DataFrame([v for v in out.values() if v['xbrl_url'] or (v['period_end'], v['consolidated']) not in has], columns=COLUMNS)


def last_due_quarter(today: date) -> pd.Timestamp:
    """The latest quarter end whose filing time has passed."""
    return pd.Timestamp(today - timedelta(days=FILED_WITHIN)) + pd.offsets.QuarterEnd(-1)


def candidates(universe: pd.DataFrame, securities: pd.DataFrame, nse: pd.DataFrame | None, today: date) -> pd.DataFrame:
    """Universe companies with a BSE code and no result of the last due quarter in NSE's table, largest first."""
    keep = set(universe.loc[universe['in_universe'].astype(bool), 'isin'].dropna())
    s = securities[securities['isin'].isin(keep) & securities['bse_code'].notna()].drop_duplicates('isin').copy()
    if nse is not None and len(nse):
        done = pd.to_datetime(nse['period_end'], errors='coerce') >= last_due_quarter(today)
        s = s[~s['isin'].isin(set(nse.loc[done, 'isin'].dropna()))]
    s['bse_code'] = s['bse_code'].astype(str).str.replace(r'\.0$', '', regex=True)
    s['_cap'] = pd.to_numeric(s.get('market_cap'), errors='coerce').fillna(0)
    return s.sort_values('_cap', ascending=False).reset_index(drop=True)


def clean(arch: pd.DataFrame, securities: pd.DataFrame, nse: pd.DataFrame | None) -> tuple[pd.DataFrame, dict]:
    """The site's table: NSE's columns, the company from its BSE code, no period and basis NSE's table already holds."""
    who = securities.dropna(subset=['bse_code']).copy()
    who['bse_code'] = who['bse_code'].astype(str).str.replace(r'\.0$', '', regex=True)
    who = who.drop_duplicates('bse_code', keep='last').set_index('bse_code')
    code = arch['bse_code'].astype(str)
    a = arch.copy()
    sym = code.map(who['nse_symbol']) if 'nse_symbol' in who else pd.Series(None, index=a.index)
    a['symbol'] = sym.where(sym.notna(), code)
    out = results.clean(a.drop(columns='bse_code'))   # `bse_code` comes back from the filing; ours is the listing's
    ours = a.set_index('event_id')['bse_code'].astype(str)
    filed = out['isin'] if 'isin' in out else pd.Series(None, index=out.index)
    out['bse_code'] = out['event_id'].map(ours)
    out['isin'] = out['bse_code'].map(who['isin'])
    out['isin_filed'] = filed.where(filed.notna() & filed.ne(out['isin']))
    out['company_display'] = out['bse_code'].map(who['display_name']) if 'display_name' in who else None
    out['company'] = out['company'].where(out['company'].notna(), out['company_display'])
    out['listed_on'] = 'bse'
    stats = {'read': len(out), 'no_company': int(out['isin'].isna().sum())}
    out = out[out['isin'].notna()]
    if nse is not None and len(nse):
        basis = lambda s: s.astype(str).str.strip().str.lower().eq('consolidated')   # noqa: E731 -- NSE: Non-Consolidated or Standalone
        held = pd.MultiIndex.from_arrays([nse['isin'], nse['period_end'].astype(str), basis(nse['consolidated'])])
        mine = pd.MultiIndex.from_arrays([out['isin'], out['period_end'].astype(str), basis(out['consolidated'])])
        on_nse = mine.isin(held)
        stats['on_nse_left_out'] = int(on_nse.sum())
        out = out[~on_nse]
    stats.update(rows=len(out), companies=int(out['isin'].nunique()))
    return out.reset_index(drop=True), stats


def _lanes(items: list, work, clients: list) -> None:
    """`work(client, item)` over the items, one lane per client; a refusal in one stops them all."""
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    stop = Event()

    def lane(n):
        for x in items[n::len(clients)]:
            if stop.is_set():
                return
            try:
                work(clients[n], x)
            except Blocked:
                stop.set()
                raise
    with ThreadPoolExecutor(len(clients)) as pool:
        for f in [pool.submit(lane, n) for n in range(len(clients))]:
            f.result()


def read_files(rows: pd.DataFrame, clients: list, stats: dict) -> pd.DataFrame:
    """`rows` with xbrl_status and xbrl_json of each file. A failed fetch stays pending; a file that is not there or does
    not parse is named so."""
    got: dict = {}

    def one(client, item):
        eid, url, code = item
        try:
            body = client.filing_xml(url, 'results_xbrl', {'bse_code': code})
            got[eid] = ('ok', json.dumps(results.parse_xbrl(body), ensure_ascii=False))
        except Missing:
            got[eid] = (NO_FILE, None)
        except Failed:
            stats['fetch_failed'] = stats.get('fetch_failed', 0) + 1
        except (ValueError, SyntaxError):   # ParseError is a SyntaxError
            got[eid] = ('failed', None)
    try:
        _lanes(list(zip(rows['event_id'], rows['xbrl_url'], rows['bse_code'])), one, clients)
    except Blocked as exc:
        stats['stopped'] = str(exc)
    rows = rows[rows['event_id'].isin(got)].copy()
    rows['xbrl_status'] = [got[e][0] for e in rows['event_id']]
    rows['xbrl_json'] = [got[e][1] for e in rows['event_id']]
    for k, n in rows['xbrl_status'].value_counts().items():
        stats[f'files_{k}'] = stats.get(f'files_{k}', 0) + int(n)
    return rows


def run(store, clients: list, today: date, max_files: int = MAX_FILES, minutes: float = 100, log=print) -> dict:
    cw, r2 = store.cw, store.r2
    read = lambda k: cw.read_parquet(r2, k)   # noqa: E731
    universe, securities, nse = (read(f'clean/current/{t}.parquet') for t in ('universe', 'securities', 'results'))
    stats: dict = {}
    if universe is None or securities is None:
        raise RuntimeError('no universe or securities table')
    who = candidates(universe, securities, nse, today)
    state = store.json(STATE) or {'listed': {}, 'ran': None}
    stats['companies'] = len(who)
    codes = list(who['bse_code'])
    ago = (today - date.fromisoformat(state['ran'])).days if state.get('ran') else None
    lately: set = set()
    try:
        if ago is not None:
            lately = {str(r.get('Scrip_cd')) for r in clients[0].results_recent(3 if ago <= 12 else 4)}
    except (Blocked, Failed) as exc:
        stats['recent_failed'] = str(exc)
    known = store.whole('results')
    # BSE's list is at times an old copy (28 Dec 2026: AK Capital's 169 filings to 2025, an hour later 183 to 12 Nov 2026): a
    # company whose last due quarter is not in the archive is asked again on every run, until it is
    now_held = known is not None and pd.to_datetime(known['period_end'], errors='coerce') >= last_due_quarter(today)
    held = set() if known is None else set(known.loc[now_held, 'bse_code'].astype(str))
    asked = [c for c in codes if c not in state['listed'] or c in lately or c not in held]
    stats['lists_to_read'] = len(asked)
    frames, listed, due = [], {}, last_due_quarter(today)

    def one(client, code):
        try:
            for _ in range(ASKS):      # the old copy and the new one come by turns: asked again while the due quarter is not in it
                got = filing_rows(client.results_list(code), code)
                frames.append(got)
                if len(got) and pd.to_datetime(got['period_end']).max() >= due:
                    break
                stats['asked_again'] = stats.get('asked_again', 0) + 1
            listed[code] = today.isoformat()
        except Failed:
            stats['lists_failed'] = stats.get('lists_failed', 0) + 1
    try:
        _lanes(asked, one, clients)
    except Blocked as exc:
        stats['stopped'] = str(exc)
    stats['lists_read'] = len(listed)
    moved = readdress(known)
    if len(moved):
        stats['asked_again_at_the_right_address'] = len(moved)
        _merge(store, moved, today.isoformat())
    new = pd.concat([f for f in frames if len(f)], ignore_index=True).drop_duplicates('event_id', keep='last') if any(len(f) for f in frames) else pd.DataFrame(columns=COLUMNS)
    if known is not None and len(new):
        new = new[~new['event_id'].isin(known['event_id'])]
    stats['filings_new'] = len(new)
    run_date = today.isoformat()
    if len(new):
        _merge(store, new, run_date)
    state['listed'].update(listed)
    if not stats.get('recent_failed') and not stats.get('stopped'):
        state['ran'] = run_date
    store.put_json(STATE, state)
    log(f'  lists: {stats}')
    arch = store.whole('results')
    if arch is None or arch.empty:
        return stats
    rank = {c: i for i, c in enumerate(codes)}
    todo = arch[arch['xbrl_status'].eq('pending')].copy()
    todo['_r'] = todo['bse_code'].map(rank).fillna(len(rank))
    todo = todo.sort_values(['period_end', '_r'], ascending=[False, True]).drop(columns='_r')
    began = time.monotonic()
    for at in range(0, min(len(todo), max_files), BATCH):
        if stats.get('stopped') or time.monotonic() - began > minutes * 60:
            break
        done = read_files(todo.iloc[at:min(at + BATCH, max_files)], clients, stats)
        if len(done):
            _merge(store, done, run_date)
        log(f'  files: {at + BATCH} of {min(len(todo), max_files)}: {stats}')
    arch = store.whole('results')
    stats['pending'] = int(arch['xbrl_status'].eq('pending').sum())
    table, stats['clean'] = clean(arch, securities, nse)
    cw.put_parquet(r2, TABLE, table)
    store.put_json(f'clean/reports/bse_results/{run_date}.json', stats)
    return stats


def _merge(store, rows: pd.DataFrame, run_date: str) -> None:
    rows = rows.drop(columns=[c for c in ('first_seen', 'last_seen') if c in rows])
    for year, part in rows.groupby(rows['period_end'].str[:4]):
        key = f'{PREFIX}year={year}.parquet'
        merged, _ = archive.merge(store.cw.read_parquet(store.r2, key), part, run_date, key='event_id')
        store.cw.put_parquet(store.r2, key, merged)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--max-files', type=int, default=MAX_FILES)
    ap.add_argument('--minutes', type=float, default=100, help='no new batch of files after this long')
    ap.add_argument('--dry-run', action='store_true')
    args = ap.parse_args(argv)
    from r2_writer import r2_client

    from collectors.bse.events import Store
    from insiders_clean.raw_store import RawStore
    today = datetime.now(IST).date()
    r2 = r2_client()
    store = Store(r2)
    if args.dry_run:
        t = {n: store.cw.read_parquet(r2, f'clean/current/{n}.parquet') for n in ('universe', 'securities', 'results')}
        who = candidates(t['universe'], t['securities'], t['results'], today)
        print(f"  {len(who)} companies to ask, {int(who['nse_symbol'].notna().sum())} of them on NSE too; largest: "
              + ', '.join(who['display_name'].head(25)))
        return 0
    raw = RawStore(r2, collector='bse_results')
    clients = [BSEClient(raw=raw, pace=PACE, allow_in_page=False) for _ in range(WORKERS)]
    try:
        pref: dict = {}
        try:
            issues.update(store, clients, today, _lanes, pref)
        except (Blocked, Failed) as exc:   # the results still have their turn; a refusal stops them at their first call
            pref['stopped'] = str(exc)
        print(f'  bse preferential issues: {json.dumps(pref, default=str)}')
        stats = run(store, clients, today, args.max_files, args.minutes)
    finally:
        for c in clients:
            c.close()
    print(f'  bse results: {json.dumps(stats, default=str)}')
    return 2 if stats.get('stopped') else 0


if __name__ == '__main__':
    sys.exit(main())
