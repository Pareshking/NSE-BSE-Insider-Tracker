"""Owners' and large holders' trades and pledges, read from the document the day it is filed (insiders_clean/same_day.py)
-> clean/current/filed_stakes.parquet and filed_pledges.parquet.

Runs after the announcements are collected (announcement-collect.yml), or alone:

    python scripts/same_day_filings.py [--nse-minutes 10] [--bse-minutes 12]

One file at a time with a pause: from NSE, then from BSE, newest first, companies of Rs 100 Cr and up. A filing read by this version is
not asked for again; one that failed is tried on the next runs, up to 5 times. A refusal (401, 403, 429) stops that exchange at once and
the run fails, after the tables are written. The text of a filing is never kept or printed: it holds tax numbers and addresses.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from datetime import datetime
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

from coming_offers import ANN_COLUMNS, IST, REFUSED, _more, todays_isin  # noqa: E402
from insiders_clean import same_day, sast  # noqa: E402

READS_KEY = 'archive/same_day/reads.parquet'
STAKES_KEY, PLEDGES_KEY = 'clean/current/filed_stakes.parquet', 'clean/current/filed_pledges.parquet'
MAX_TRIES = 5
PAUSE = {'nse': 2.0, 'bse': 5.0}
NUMBERS = ('shares_traded', 'percent_equity_traded', 'shares_acquired', 'shares_sold', 'shares_after', 'pct_acquired', 'pct_sold', 'post_stake_pct',
           'shares', 'pct_of_company', 'encumbered_shares', 'encumbered_pct', 'post_event_holding', 'post_event_holding_pct')
DAYS = ('transaction_date', 'trade_date_from', 'trade_date_to', 'broadcast_date', 'broadcast_ts', 'event_from', 'event_to', 'reporting_date')


# nothing a second look at the page could change
LATE = same_day.LATE_DAYS   # days from a trade to its filing beyond which a second look's day is not believed
SURE = re.compile('another company|no shares moved')


def read_one(row: dict, download, text_of, again=None) -> dict:
    """One filing read. `again` (`turned_pages.texts`) gives its pages read a second time, turned the right way up: asked for only when the
    first reading proves nothing. Its two readings must not contradict each other."""
    data = download(row['file_url'])
    text, notes = text_of(data, limit=None)
    ok = lambda s, e: {'status': 'ok', 'reason': None, 'rows': json.dumps({'stakes': s, 'pledges': e}, default=str)}  # noqa: E731
    if len(text.strip()) < 200:
        first = {'status': 'no_text', 'reason': 'the filing is a scan with no text we could read', 'rows': None}
    elif any(n.startswith('pages without text') for n in notes):   # rule 8: never half a document
        first = {'status': 'part', 'reason': 'some of the filing’s pages could not be read', 'rows': None}
    else:
        reason, stakes, pledges = same_day.read(text, row)
        if not reason:
            return ok(stakes, pledges)
        first = {'status': 'not_read', 'reason': reason, 'rows': None}
    if again is None or SURE.search(first['reason']):
        return first
    tries = [same_day.read(t, row) for t in again(data) if len(t.strip()) >= 200]
    filed = pd.Timestamp(str(row['broadcast_at'])[:10])
    late = [any((filed - r['trade_date_to']).days > LATE for r in s) for _, s, _ in tries]   # "23" read as "3": the law gives two working days
    got = [(s, e) for (reason, s, e), old in zip(tries, late) if not reason and not old]
    if any(late) and not got:
        return {**first, 'reason': 'the day of the trade could not be read'}
    if got and len({_figures(*g) for g in got}) == 1:
        return ok(*got[0])
    sure = next((r for r, _, _ in tries if r and SURE.search(r)), None)
    if got:
        return {**first, 'reason': 'two readings of the scan do not agree'}
    return {**first, 'status': 'not_read', 'reason': sure} if sure else first


def _figures(stakes: list, pledges: list) -> tuple:
    return (tuple((r['action_type'], r['shares_traded'], r['shares_after'], str(r['transaction_date'])) for r in stakes),
            tuple((r['event_type'], r['shares'], r['post_event_holding'], str(r['event_from'])) for r in pledges))


def run(want: pd.DataFrame, old: pd.DataFrame | None, download, text_of, minutes: dict, sleep=time.sleep, clock=time.monotonic, again=None) -> tuple[pd.DataFrame, dict]:
    """(every reading so far, the counts). BSE's copy of a filing NSE's list has as well is read last: the same trade, mostly."""
    have = {r['event_id']: r for r in old.to_dict('records')} if old is not None and len(old) else {}
    def finished(r):
        v = r.get('version') or 0
        if str(r.get('broadcast_at'))[:19].replace(' ', 'T') in same_day.AGAIN and v < same_day.VERSION:
            return False
        return v >= (same_day.GOOD_SINCE.get(r.get('about'), same_day.VERSION) if r['status'] == 'ok' else same_day.TRIED_SINCE) and (r['status'] != 'failed' or (r.get('tries') or 0) >= MAX_TRIES)
    done = {e for e, r in have.items() if finished(r)}
    n = {}
    for ex in ('nse', 'bse'):
        w = want[want['exchange'].eq(ex)] if len(want) else want
        k = n[ex] = {'filings': len(w), 'already_read': int(w['event_id'].isin(done).sum()) if len(w) else 0, 'asked': 0, 'left_for_next_run': 0, 'refused': None}
        if ex == 'bse' and len(w):
            on_nse = set(zip(want.loc[want['exchange'].eq('nse'), 'isin'], want.loc[want['exchange'].eq('nse'), 'broadcast_at'].astype(str).str[:10]))
            w = w.assign(_two=[x in on_nse for x in zip(w['isin'], w['broadcast_at'].astype(str).str[:10])], _doubt=[4 <= ((have.get(e) or {}).get('version') or 0) < same_day.VERSION and have[e]['status'] == 'ok' for e in w['event_id']]
                         ).sort_values(['_doubt', '_two', 'broadcast_at'], ascending=[False, True, False], kind='stable')   # a reading by a rule since corrected is looked at first
        start = clock()
        for row in w[~w['event_id'].isin(done)].to_dict('records') if len(w) else []:
            if k['refused']:
                break
            if clock() - start > minutes[ex] * 60:
                k['left_for_next_run'] += 1
                continue
            if k['asked']:
                sleep(PAUSE[ex])
            k['asked'] += 1
            base = {c: row.get(c) for c in same_day.READ_COLUMNS if c in row} | {'broadcast_at': str(row['broadcast_at']), 'version': same_day.VERSION}
            tries = int((have.get(row['event_id']) or {}).get('tries') or 0) + 1
            try:
                have[row['event_id']] = {**base, **read_one(row, download, text_of, again), 'tries': tries}
            except Exception as exc:  # noqa: BLE001 -- one file failing is written down, and the next is read
                code = getattr(getattr(exc, 'response', None), 'status_code', None)
                if code in REFUSED:
                    k['refused'] = code
                    break
                have[row['event_id']] = {**base, 'status': 'failed', 'reason': f'the filing could not be downloaded or opened ({code or type(exc).__name__})', 'rows': None, 'tries': tries}
    reads = pd.DataFrame(list(have.values())).reindex(columns=same_day.READ_COLUMNS + ['rows'])
    seen = reads[reads['event_id'].isin(set(want['event_id']))] if len(want) else reads
    n['of_the_window'] = seen['status'].value_counts().to_dict()
    n['not_read'] = seen.loc[seen['status'].ne('ok'), 'reason'].value_counts().to_dict()
    return reads, n


def _known(*lists) -> set:
    """(issuer, the name in letters only) of everyone a company's own lists call its promoter."""
    out = set()
    for t, who in lists:
        if t is not None and {'isin', who} <= set(t.columns):
            out |= set(zip(t['isin'].astype(str).str[:7], t[who].map(_bare)))
    return {(i, w) for i, w in out if i.startswith('IN') and len(w) > 5}


def _bare(name) -> str:
    return ''.join(sorted(re.sub(r'[^a-z ]|\b(?:mr|mrs|ms|dr|shri|smt|limited|ltd|private|pvt|llp)\b', ' ', str(name).lower()).split()))


def tables(reads: pd.DataFrame, known: set = frozenset()) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    got = [json.loads(x) for x in reads.loc[reads['status'].eq('ok'), 'rows']]
    s, e = same_day.tidy(pd.DataFrame([r for g in got for r in g['stakes']]).reindex(columns=same_day.STAKE_COLUMNS), pd.DataFrame([r for g in got for r in g['pledges']]).reindex(columns=same_day.PLEDGE_COLUMNS))
    for t in (s, e):
        for c in t.columns:
            if c in NUMBERS:
                t[c] = pd.to_numeric(t[c], errors='coerce').astype('float64')
            elif c in DAYS:
                t[c] = pd.to_datetime(t[c], errors='coerce', format='mixed')
    named = [(str(i)[:7], _bare(re.sub(r' and others$', '', str(n)))) in known for i, n in zip(s['isin'], s['acquirer_name'])]
    s['is_promoter'] = (s['is_promoter'].astype('boolean').fillna(False) | pd.Series(named, index=s.index, dtype='boolean')).astype(bool)
    s['is_market'] = s['is_market'].astype('boolean')
    counts: dict = {}
    if len(s):
        s, counts = sast.hold_back(s)
    return s, e, counts


def filings(r2, today, sec: pd.DataFrame, universe: set) -> pd.DataFrame:
    """The announcements of the window from both exchanges in one shape, companies of the universe only."""
    from clean_writer import read_parquet
    months = pd.period_range(pd.Timestamp(today) - pd.Timedelta(days=same_day.WINDOW_DAYS), today, freq='M')
    get = lambda ex: [p for p in (read_parquet(r2, f'archive/announcements/{ex}/year={m.year}/month={m.month:02d}.parquet') for m in months) if p is not None and len(p)]  # noqa: E731
    nse, bse = get('nse'), get('bse')
    if not nse or not bse:
        raise SystemExit(f'no announcements in the archive for the window ({"NSE" if not nse else "BSE"}): nothing written')
    a = todays_isin(pd.concat([p[ANN_COLUMNS] for p in nse], ignore_index=True), sec).assign(exchange='nse', subcategory='')
    s = sec[sec['bse_code'].notna()]
    code = s['bse_code'].astype(str).str.replace(r'\.0$', '', regex=True)
    ids = dict(zip(code, zip(s['isin'], s['nse_symbol'].fillna(code), s['name'] if 'name' in s else code)))
    b = pd.concat(bse, ignore_index=True)
    b = b[b['bse_code'].astype(str).isin(ids)]
    k = b['bse_code'].astype(str).map(ids)
    b = b.assign(isin=k.str[0], symbol=k.str[1], exchange='bse', text=b['headline'].fillna('').astype(str) + ' ' + b['raw_json'].map(_more), subject=b['subject'].fillna(''), subcategory=b['subcategory'].fillna(''))
    both = pd.concat([a, b[a.columns]], ignore_index=True)
    return both[both['isin'].isin(universe)]


# the printed words of the forms: every other word is masked when a layout is shown, so no name, address or tax number is printed
FORM_WORDS = frozenset("""a an and or of the to in on by for from with as at is are be under before after holding held hold shares share carrying voting rights right details detail acquisition acquisitions acquired
sale sold disposal disposed purchase purchased equity total capital wherever applicable number no nil na diluted target company tc name names acquirer acquirers seller sellers persons acting concert pac pacs whether
belongs promoter promoters group yes not stock exchange exchanges listed nature encumbrance encumbered pledge lien non undertaking others otherwise than warrants convertible securities any other instrument that entitles
receive specify each category consideration mode open market off public issue preferential allotment inter-se transfer etc date receipt intimation whichever said gift consisting divided into each paid up regulation
disclosure disclosures sebi block deal bulk conversion secondary released invoked vr vrs post pre event events type creation release invocation reason entity favour lender table already jan feb mar apr may jun jul aug
sep oct nov dec january february march april june july august september october november december individual trust limited private ltd pvt fund mutual e.g scheme merger amalgamation transmission""".split())


def masked(text: str) -> str:
    text = re.sub(r'\b[A-Z]{5}\d{4}[A-Z]\b|\b(?:\d{10}|\d{6})\b(?!,)|(?<=DIN)\W*\d+|(?<=M\. No)\W*\w+', '#', text)
    return re.sub(r"[^\W\d_][^\s\d()/,;:|]*", lambda m: m.group(0) if m.group(0).lower().strip(".'-’") in FORM_WORDS else 'x' * min(len(m.group(0)), 4), text)


def layouts(reads: pd.DataFrame, picks: list, download, text_of, sleep=time.sleep, again=None) -> None:
    """Print the form part of filings that were not read, masked: the way to see why (the text itself is never stored)."""
    for i, p in enumerate(picks):
        sym, _, when = p.partition('@')   # a part of the file's name, or SYMBOL@2026-12-30T17:29
        hit = reads[reads['symbol'].astype(str).eq(sym) & reads['broadcast_at'].astype(str).str.startswith(when)] if when else reads[reads['file_url'].astype(str).str.contains(p, regex=False)]
        if hit.empty:
            print(f'##### {p}: not among the readings')
            continue
        if i:
            sleep(PAUSE['bse'])
        row = {'broadcast_at': '2026-01-01', 'isin': '', 'company': '', 'exchange': '', 'about': 'stake', 'event_id': ''} | hit.iloc[0].to_dict()
        data = download(row['file_url'])
        text, notes = text_of(data, limit=None)
        shown = [('', text)]
        if again is not None and same_day.read(text, row)[0]:
            shown = [(f' look {k}', t) for k, t in enumerate(again(data), 2)] or shown
        for k, t in shown:
            reason, stakes, pledges = same_day.read(t, row)
            print(f'##### {row["symbol"]} {p}{k}: {reason or "READ"}; {len(t)} characters, {[n for n in notes if "MB" not in n]}')
            for r in (*stakes, *pledges):   # no name: the log is public
                print('  >>', {c: str(v)[:22] for c, v in r.items() if c in NUMBERS + DAYS + ('action_type', 'event_type', 'mode', 'is_promoter', 'encumbrance_type') and v is not None and c not in ('broadcast_date', 'broadcast_ts')},
                      'named' if (r.get('acquirer_name') or r.get('promoter_name')) not in (None, same_day.NO_NAME, same_day.NO_NAME_OTHER) else 'no name')
            at = re.search(r'name\(?s?\)?\s*of the target|before\s+the\s(?!said)|carrying\s+voting|encumbrance\s+has', t, re.I)
            lines = [re.sub(r' {3,}', '   ', x)[:170] for x in masked(t[max(0, (at.start() if at else 0) - 300):][:9000]).split('\n') if x.strip()]
            print('\n'.join(lines)[:4500])


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--nse-minutes', type=float, default=10)
    ap.add_argument('--bse-minutes', type=float, default=12)
    ap.add_argument('--layouts', default='', help='show these filings, masked, and read nothing else: parts of their file names or SYMBOL@time, separated by commas')
    a = ap.parse_args()
    import announcement_sample
    import turned_pages
    from clean_writer import put, put_parquet, read_parquet
    from r2_writer import r2_client
    announcement_sample.log = lambda *_: None   # it prints each file's name, which can hold a person's, and this log is public
    r2, today = r2_client(), datetime.now(IST).date()
    if a.layouts.strip():
        layouts(read_parquet(r2, READS_KEY), [x.strip() for x in a.layouts.split(',') if x.strip()], announcement_sample.download, announcement_sample.text_of, again=turned_pages.texts)
        return 0
    sec, uni = read_parquet(r2, 'clean/current/securities.parquet'), read_parquet(r2, 'clean/current/universe.parquet')
    want = same_day.wanted(filings(r2, today, sec, set(uni.loc[uni['in_universe'].astype(bool), 'isin'])), today)
    reads, n = run(want, read_parquet(r2, READS_KEY), announcement_sample.download, announcement_sample.text_of, {'nse': a.nse_minutes, 'bse': a.bse_minutes}, again=turned_pages.texts)
    trades = read_parquet(r2, 'clean/current/insider_trades.parquet')
    owners = trades[trades['person_role'].isin(['promoter', 'promoter_group'])]
    stakes, pledges, n['held_back'] = tables(reads, _known((owners, 'person_name'), (read_parquet(r2, 'clean/current/promoter_group.parquet'), 'member_name'), (read_parquet(r2, 'clean/current/bse_promoter_group.parquet'), 'member_name')))
    n['stakes'], n['pledges'] = len(stakes), len(pledges)
    put_parquet(r2, READS_KEY, reads)
    put_parquet(r2, STAKES_KEY, stakes)
    put_parquet(r2, PLEDGES_KEY, pledges)
    put(r2, f'clean/reports/same_day/{today}.json', json.dumps(n, indent=2, default=str).encode(), 'application/json')
    print(json.dumps(n, indent=2, default=str))
    # company, day and figures only: the log is public
    print(stakes.sort_values('broadcast_ts')[['symbol', 'broadcast_ts', 'action_type', 'shares_traded', 'percent_equity_traded', 'post_stake_pct', 'is_promoter', 'mode', 'trade_date_to', 'held_back_reason', 'listed_on']].to_string(index=False) if len(stakes) else 'no trade read')
    print(pledges.sort_values('broadcast_date')[['symbol', 'broadcast_date', 'event_type', 'encumbrance_type', 'shares', 'pct_of_company', 'post_event_holding_pct', 'event_from', 'listed_on']].to_string(index=False) if len(pledges) else 'no pledge read')
    bad = reads[reads['event_id'].isin(set(want['event_id'])) & reads['status'].ne('ok')]
    bad = bad.assign(file_url=[u.rsplit('/', 1)[-1] if x == 'bse' else '_'.join(u.rsplit('/', 1)[-1].split('_')[:2]) for x, u in zip(bad['exchange'], bad['file_url'])])
    print(bad[['symbol', 'exchange', 'broadcast_at', 'about', 'reason', 'file_url']].to_string(index=False) if len(bad) else 'every filing asked for was read')
    refused = [ex for ex in ('nse', 'bse') if n[ex]['refused']]
    for ex in refused:
        print(f'{ex.upper()} refused a file ({n[ex]["refused"]}): stopped asking; the rest is read on the next run')
    return 1 if refused else 0


if __name__ == '__main__':
    raise SystemExit(main())
