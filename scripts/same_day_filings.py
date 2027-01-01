"""Owners' and large holders' trades and pledges, read from the document the day it is filed (insiders_clean/same_day.py)
-> clean/current/filed_stakes.parquet and filed_pledges.parquet.

Runs after the announcements are collected (announcement-collect.yml), or alone:

    python scripts/same_day_filings.py [--nse-minutes 25] [--bse-minutes 40]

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
import filed_check_run  # noqa: E402
import scan_readers  # noqa: E402
from insiders_clean import filed_check, same_day, sast  # noqa: E402

READS_KEY = 'archive/same_day/reads.parquet'
STAKES_KEY, PLEDGES_KEY = 'clean/current/filed_stakes.parquet', 'clean/current/filed_pledges.parquet'
MAX_TRIES = 5
PAUSE = {'nse': 2.0, 'bse': 5.0}
NUMBERS = ('shares_traded', 'percent_equity_traded', 'shares_acquired', 'shares_sold', 'shares_after', 'pct_acquired', 'pct_sold', 'post_stake_pct',
           'shares', 'pct_of_company', 'encumbered_shares', 'encumbered_pct', 'post_event_holding', 'post_event_holding_pct')
DAYS = ('transaction_date', 'trade_date_from', 'trade_date_to', 'broadcast_date', 'broadcast_ts', 'event_from', 'event_to', 'reporting_date')


# nothing a second look at the page could change
LATE = same_day.LATE_DAYS   # days from a trade to its filing beyond which a second look's day is not believed
SURE = re.compile('another company|no shares moved|sales of years')


def read_one(row: dict, download, text_of, scans=None, old: dict | None = None) -> dict:
    """One filing read. A typed document is read from its own text. A scan is read by `scans` (`scan_readers.Readers`), and kept only when two
    readings give the same figures: two readers, or one and the text layer the scanner made. `old`: what this filing gave before; it counts
    as a reading, and stands while no reader gives another figure."""
    data = download(row['file_url'])
    text, notes = text_of(data, limit=None)
    ok = lambda s, e, by: {'status': 'ok', 'reason': None, 'read_by': by, 'rows': json.dumps({'stakes': s, 'pledges': e}, default=str)}  # noqa: E731
    pages, scan = scan_readers.pages(data) if scans is not None else (0, False)
    typed = None
    if len(text.strip()) < 200:
        first = {'status': 'no_text', 'reason': 'the filing is a scan with no text we could read', 'rows': None}
    elif any(n.startswith('pages without text') for n in notes):   # rule 8: never half a document
        first = {'status': 'part', 'reason': 'some of the filing’s pages could not be read', 'rows': None}
    else:
        typed = same_day.read(text, row)
        if not typed[0] and not scan:
            return ok(*typed[1:], 'text')
        first = {'status': 'not_read', 'reason': typed[0], 'rows': None}
    if scans is None or not pages or (not scan and SURE.search(first['reason'])):
        return first
    before = json.loads(old['rows']) if old and old.get('status') == 'ok' and old.get('rows') else None
    if pages > scan_readers.MAX_PAGES:
        return ok(before['stakes'], before['pledges'], 'before') if before else {**first, 'status': 'not_read', 'reason': f'a scan of more than {scan_readers.MAX_PAGES} pages'}
    up = scans.ready()
    prior = (before['stakes'], before['pledges']) if before else None
    prior_counts = bool(old) and (old.get('version') or 0) < 12 and not typed   # a reading of its own, not the vote of today's readers
    tries = {'layer': typed} if typed else {}
    settled = None

    def votes():
        """figures -> the readings that give them. A trade dated long before its filing is a digit the scan lost: not a reading."""
        out: dict = {}
        for by, (reason, s, e) in tries.items():
            if not reason and not any((filed - r['trade_date_to']).days > LATE for r in s):
                out.setdefault(_figures(s, e), []).append(by)
        if before and 'layer' not in tries:
            out.setdefault(_figures(before['stakes'], before['pledges']), []).append('before')
        return out
    filed = pd.Timestamp(str(row['broadcast_at'])[:10])
    for names in ([n for n in scan_readers.FIRST if n in up], [n for n in (scan_readers.THEN,) if n in up]):
        tries |= {n: same_day.read(t, row) if len(t.strip()) >= 200 else ('the scan could not be read', [], []) for n, t in scans.ask(names, data, pages).items()}
        got = votes()
        best = max(got.values(), key=len, default=[])
        if len(best) >= 2 and sum(len(v) == len(best) for v in got.values()) == 1:
            if set(best) - {'before', 'layer'}:
                same = [tries[n][1:] for n in best if n != 'before']
                settled = ok(*_fullest(same, prior, prior_counts), '+'.join(best))
                if any(sum(bool(g[0][i].get('is_market')) for g in same) == 1 for i in range(len(same[0][0]))) and scan_readers.THEN not in tries and scan_readers.THEN in up:
                    continue   # one alone says "on the market": the third reader settles that
                return settled
        if not got:   # a third reading would stand alone
            break
    if settled:
        return settled
    told = [r for r, _, _ in tries.values() if r and SURE.search(r)]
    if (no := next((r for r in told if told.count(r) > 1), None)):   # two readings say why there is no trade in it: an earlier reading does not stand against that
        return {**first, 'status': 'not_read', 'reason': no}
    if len(got) > 1:
        return {**first, 'status': 'not_read', 'reason': 'two readings of the scan do not agree'}
    if best == ['before']:
        return ok(*_fullest([(before['stakes'], before['pledges'])]), 'before')
    if best:
        return {**first, 'status': 'not_read', 'reason': 'only one reader could read the scan'}
    why = [r for r, s, _ in tries.values() if r] + ['the day of the trade could not be read' for r, _, _ in tries.values() if not r]
    return {**first, 'status': 'not_read', 'reason': next((r for r in why if SURE.search(r) and why.count(r) > 1), max(why, key=why.count))}


def _fullest(readings: list, before: tuple | None = None, before_counts: bool = False) -> tuple[list, list]:
    """Of readings whose figures agree, the one that lost the fewest words (the name, how it was traded). "On the market" is what makes a trade
    a signal, so it needs two readings too, and none against it; else it is left blank (543860: a 60% holding passed inside a family was "open
    market" to one reader, 31 Dec 2026). `before`, the filing's earlier reading, can always speak against it, and for it with `before_counts`."""
    known = lambda g: sum(v is not None and v == v and v not in (same_day.NO_NAME, same_day.NO_NAME_OTHER) for rs in g for r in rs for v in r.values())  # noqa: E731
    stakes, pledges = max(readings, key=known)
    earlier = {_figures([r], []): r.get('is_market') for r in before[0]} if before else {}
    out = []
    for i, r in enumerate(stakes):
        said = [bool(g[0][i]['is_market']) for g in readings if g[0][i].get('is_market') is not None]
        old = earlier.get(_figures([r], []))
        if old is not None and (before_counts or not old):
            said.append(bool(old))
        sure = not said or not any(said) or (all(said) and len(said) > 1)
        off = next((g[0][i] for g in readings if g[0][i].get('is_market') is False), None)
        out.append({**r, 'mode': None, 'is_market': None} if not sure else {**r, 'mode': off['mode'], 'is_market': False} if off and r.get('is_market') is None else r)
    return out, pledges


def _in_doubt(rows) -> bool:
    """A reading of before version 14 that may hold one of its two faults: the stock's own code taken for the holder's name, or the purchases of
    years as one day's (they come to the 2% that must be filed)."""
    return any(re.search(r'symbol|scrip|isin|\bcode\b', str(r.get('acquirer_name')), re.I) or (r.get('is_market') and abs(r.get('percent_equity_traded') or 0) >= 1.9)
               for r in json.loads(rows or '{}').get('stakes', []))


def _figures(stakes: list, pledges: list) -> tuple:
    """What two readings must share: the side, shares, holding left, day, and whether the holder is an owner."""
    n = lambda v: None if v is None or v != v else float(v)  # noqa: E731
    d = lambda v: str(v)[:10]  # noqa: E731
    return (tuple((r['action_type'], n(r['shares_traded']), n(r['shares_after']), d(r['transaction_date']), bool(r['is_promoter'])) for r in stakes),
            tuple(sorted((r['event_type'], n(r['shares']), n(r['post_event_holding']), d(r['event_from'])) for r in pledges)))


def rewritten(old: pd.DataFrame | None, new: pd.DataFrame) -> list[str]:
    """One line for every filing read before whose figures are now others, or which is no longer read: company, day and figures, no name."""
    if old is None or old.empty:
        return []
    was, out = {r['event_id']: r for r in old.to_dict('records') if r['status'] == 'ok'}, []
    both = lambda r: [x or [] for x in (json.loads(r.get('rows') or '{}').get(k) for k in ('stakes', 'pledges'))] if r['status'] == 'ok' else [[], []]  # noqa: E731
    say = lambda f: '; '.join(' '.join(str(v) for v in x) for part in f for x in part) or 'not read'  # noqa: E731
    for r in new.to_dict('records'):
        before = was.get(r['event_id'])
        if before is not None:
            a, b = _figures(*both(before)), _figures(*both(r))
            if a != b:
                out.append(f'{r["symbol"]} {str(r["broadcast_at"])[:16]}: {say(a)} -> {say(b)}')
    return out


def run(want: pd.DataFrame, old: pd.DataFrame | None, download, text_of, minutes: dict, sleep=time.sleep, clock=time.monotonic, scans=None) -> tuple[pd.DataFrame, dict]:
    """(every reading so far, the counts). BSE's copy of a filing NSE's list has as well is read last: the same trade, mostly."""
    have = {r['event_id']: r for r in old.to_dict('records')} if old is not None and len(old) else {}
    def finished(r):
        v = r.get('version') or 0
        if str(r.get('broadcast_at'))[:19].replace(' ', 'T') in same_day.AGAIN and v < same_day.VERSION:
            return False
        if v == 12 and r['status'] == 'ok' and r.get('read_by') not in (None, 'text') and '"is_market": true' in str(r.get('rows')):   # one reader's "on the market" was enough then
            return False
        if v < 14 and r['status'] == 'ok' and _in_doubt(r.get('rows')):
            return False
        return v >= (same_day.GOOD_SINCE.get(r.get('about'), same_day.VERSION) if r['status'] == 'ok' else same_day.TRIED_SINCE) and (r['status'] != 'failed' or (r.get('tries') or 0) >= MAX_TRIES)
    done = {e for e, r in have.items() if finished(r)}
    n = {}
    for ex in ('nse', 'bse'):
        w = want[want['exchange'].eq(ex)] if len(want) else want
        k = n[ex] = {'filings': len(w), 'already_read': int(w['event_id'].isin(done).sum()) if len(w) else 0, 'asked': 0, 'left_for_next_run': 0, 'refused': None}
        if len(w):   # what was never read comes first, then readings an earlier version made, checked again; BSE's copy of a filing NSE has as well is last
            on_nse = set(zip(want.loc[want['exchange'].eq('nse'), 'isin'], want.loc[want['exchange'].eq('nse'), 'broadcast_at'].astype(str).str[:10])) if ex == 'bse' else set()
            w = w.assign(_two=[x in on_nse for x in zip(w['isin'], w['broadcast_at'].astype(str).str[:10])], _again=[(have.get(e) or {}).get('status') == 'ok' for e in w['event_id']]
                         ).sort_values(['_again', '_two', 'broadcast_at'], ascending=[True, True, False], kind='stable')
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
                have[row['event_id']] = {**base, **read_one(row, download, text_of, scans, have.get(row['event_id'])), 'tries': tries}
            except scan_readers.ReadersDown as exc:   # says nothing about the filing: it waits, and the run fails at its end
                k['left_for_next_run'] += 1
                n['readers_down'] = str(exc) or 'not set up'
            except Exception as exc:  # noqa: BLE001 -- one file failing is written down, and the next is read
                code = getattr(getattr(exc, 'response', None), 'status_code', None)
                if code in REFUSED:
                    k['refused'] = code
                    break
                if (have.get(row['event_id']) or {}).get('status') == 'ok':   # a check of an earlier reading that did not come off: it stands, and is tried again
                    continue
                have[row['event_id']] = {**base, 'status': 'failed', 'reason': f'the filing could not be downloaded or opened ({code or type(exc).__name__})', 'rows': None, 'tries': tries}
    reads = pd.DataFrame(list(have.values())).reindex(columns=same_day.READ_COLUMNS + ['read_by', 'rows'])
    seen = reads[reads['event_id'].isin(set(want['event_id']))] if len(want) else reads
    n['of_the_window'] = seen['status'].value_counts().to_dict()
    n['read_by'] = seen.loc[seen['status'].eq('ok'), 'read_by'].fillna('not checked again yet').value_counts().to_dict()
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
    good = reads[reads['status'].eq('ok')]
    by = good['read_by'] if 'read_by' in good else pd.Series(None, index=good.index, dtype=object)
    got = [{k: [{**r, 'from_scan': None if b is None or b != b else b != 'text'} for r in rs] for k, rs in json.loads(x).items()} for x, b in zip(good['rows'], by)]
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
    s = same_day.not_on_market(s)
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


def layouts(reads: pd.DataFrame, picks: list, download, text_of, sleep=time.sleep, scans=None) -> None:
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
        shown, (pages, _) = [('', text)], scan_readers.pages(data) if scans is not None else (0, False)
        if 0 < pages <= scan_readers.MAX_PAGES and same_day.read(text, row)[0]:
            shown = [(f' by {n}', t) for n, t in scans.ask(scans.ready(), data, pages).items()]
        for k, t in shown:
            reason, stakes, pledges = same_day.read(t, row)
            print(f'##### {row["symbol"]} {p}{k}: {reason or "READ"}; {len(t)} characters, {[n for n in notes if "MB" not in n]}')
            for r in (*stakes, *pledges):   # no name: the log is public
                print('  >>', {c: str(v)[:22] for c, v in r.items() if c in NUMBERS + DAYS + ('action_type', 'event_type', 'mode', 'is_promoter', 'encumbrance_type') and v is not None and c not in ('broadcast_date', 'broadcast_ts')},
                      'named' if (r.get('acquirer_name') or r.get('promoter_name')) not in (None, same_day.NO_NAME, same_day.NO_NAME_OTHER) else 'no name')
            at = re.search(r'name\(?s?\)?\s*of the target|before\s+the\s(?!said)|carrying\s+voting|encumbrance\s+has', t, re.I)
            lines = [re.sub(r' {3,}', '   ', x)[:170] for x in masked(t[max(0, (at.start() if at else 0) - 300):][:9000]).split('\n') if x.strip()]
            print('\n'.join(lines)[:4500])


def beside_the_data(r2, stakes: pd.DataFrame, pledges: pd.DataFrame, reads: pd.DataFrame) -> tuple:
    """(trades, pledges, the check's table, its counts): what was read beside the exchanges' own data, which wins where the shares or the side
    differ. If the check fails, what was read is still written, the table is None and the run ends red."""
    try:
        checked = filed_check_run.run(r2, stakes, pledges, reads)
        return filed_check.hold(stakes, checked, 'trade'), filed_check.hold(pledges, checked, 'pledge'), checked, filed_check.counts(checked)
    except Exception as exc:  # noqa: BLE001
        return stakes, pledges, None, f'failed: {type(exc).__name__}: {str(exc)[:200]}'


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--nse-minutes', type=float, default=25)
    ap.add_argument('--bse-minutes', type=float, default=40)
    ap.add_argument('--layouts', default='', help='show these filings, masked, and read nothing else: parts of their file names or SYMBOL@time, separated by commas; "trial": read as the nightly run does, print every stored reading that changes, write nothing')
    a = ap.parse_args()
    import announcement_sample
    from clean_writer import put, put_parquet, read_parquet
    from r2_writer import r2_client
    announcement_sample.ocr_page = lambda *_, **__: ''   # a page with no text is a scan, and scans are for the readers below
    scans = scan_readers.Readers()
    announcement_sample.log = lambda *_: None   # it prints each file's name, which can hold a person's, and this log is public
    r2, today = r2_client(), datetime.now(IST).date()
    trial = a.layouts.strip() == 'trial'
    if a.layouts.strip() and not trial:
        layouts(read_parquet(r2, READS_KEY), [x.strip() for x in a.layouts.split(',') if x.strip()], announcement_sample.download, announcement_sample.text_of, scans=scans)
        return 0
    sec, uni = read_parquet(r2, 'clean/current/securities.parquet'), read_parquet(r2, 'clean/current/universe.parquet')
    want = same_day.wanted(filings(r2, today, sec, set(uni.loc[uni['in_universe'].astype(bool), 'isin'])), today)
    old = read_parquet(r2, READS_KEY)
    reads, n = run(want, old, announcement_sample.download, announcement_sample.text_of, {'nse': a.nse_minutes, 'bse': a.bse_minutes}, scans=scans)
    lines = rewritten(old, reads)
    print(f'{len(lines)} stored readings changed', *lines, sep='\n  ')
    if trial:
        print(json.dumps(n, indent=2, default=str), 'a trial: nothing written', sep='\n')
        scans.close()
        return 0
    trades = read_parquet(r2, 'clean/current/insider_trades.parquet')
    owners = trades[trades['person_role'].isin(['promoter', 'promoter_group'])]
    stakes, pledges, n['held_back'] = tables(reads, _known((owners, 'person_name'), (read_parquet(r2, 'clean/current/promoter_group.parquet'), 'member_name'), (read_parquet(r2, 'clean/current/bse_promoter_group.parquet'), 'member_name')))
    stakes, pledges, checked, n['check'] = beside_the_data(r2, stakes, pledges, reads)
    n['stakes'], n['pledges'] = len(stakes), len(pledges)
    put_parquet(r2, READS_KEY, reads)
    put_parquet(r2, STAKES_KEY, stakes)
    put_parquet(r2, PLEDGES_KEY, pledges)
    if checked is not None:
        put_parquet(r2, filed_check_run.CHECK_KEY, checked)
    put(r2, f'clean/reports/same_day/{today}.json', json.dumps(n, indent=2, default=str).encode(), 'application/json')
    print(json.dumps(n, indent=2, default=str))
    # company, day and figures only: the log is public
    print(stakes.sort_values('broadcast_ts')[['symbol', 'broadcast_ts', 'action_type', 'shares_traded', 'percent_equity_traded', 'post_stake_pct', 'is_promoter', 'mode', 'trade_date_to', 'held_back_reason', 'listed_on']].to_string(index=False) if len(stakes) else 'no trade read')
    print(pledges.sort_values('broadcast_date')[['symbol', 'broadcast_date', 'event_type', 'encumbrance_type', 'shares', 'pct_of_company', 'post_event_holding_pct', 'event_from', 'listed_on']].to_string(index=False) if len(pledges) else 'no pledge read')
    bad = reads[reads['event_id'].isin(set(want['event_id'])) & reads['status'].ne('ok')]
    bad = bad.assign(file_url=[u.rsplit('/', 1)[-1] if x == 'bse' else '_'.join(u.rsplit('/', 1)[-1].split('_')[:2]) for x, u in zip(bad['exchange'], bad['file_url'])])
    print(bad[['symbol', 'exchange', 'broadcast_at', 'about', 'reason', 'file_url']].to_string(index=False) if len(bad) else 'every filing asked for was read')
    if checked is not None:
        filed_check_run.show(checked)
    refused = [ex for ex in ('nse', 'bse') if n[ex]['refused']]
    for ex in refused:
        print(f'{ex.upper()} refused a file ({n[ex]["refused"]}): stopped asking; the rest is read on the next run')
    if n.get('readers_down'):
        print(f'the scan readers did not start ({n["readers_down"]}): scans wait for the next run')
    scans.close()
    if checked is None:
        print(f'the check against the exchanges\' data did not run ({n["check"]})')
    return 1 if refused or n.get('readers_down') or checked is None else 0


if __name__ == '__main__':
    raise SystemExit(main())
