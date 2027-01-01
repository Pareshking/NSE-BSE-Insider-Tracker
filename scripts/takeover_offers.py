"""Takeover offers from the day they are announced -> clean/current/takeover_offers.parquet (insiders_clean/takeovers.py).

    python scripts/takeover_offers.py            # after the announcements are collected (announcement-collect.yml); TAKEOVER_MINUTES, 20 if unset

The announcements are in the archive already, BSE's first (every offer with a BSE-listed company is filed there), NSE's for the
companies BSE does not list. Their documents are read one at a time with a pause, offers that are on first, and only until the offer's
price, dates and buyer are known; a correction is always read. SEBI keeps the same documents on its own page (the newest 25 offers): a
second copy where the exchange's is a scan we cannot read, and a check that no offer is missing. A refusal (401, 403, 429) ends that
source's reading. Only the terms are kept (archive/takeover_offers/reads.parquet), never the text: these filings name private persons.
"""
from __future__ import annotations

import html
import json
import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

from insiders_clean import takeovers as tk  # noqa: E402

IST = timezone(timedelta(hours=5, minutes=30))
READS_KEY = 'archive/takeover_offers/reads.parquet'
CLEAN_KEY = 'clean/current/takeover_offers.parquet'
MONTHS_BACK = 15     # Castrol India: announced 24 Dec 2025, its detailed statement on 6 Nov 2026
MAX_TRIES = 4
PAUSE = {'bse': 5.0, 'nse': 2.0, 'sebi': 1.0}
REFUSED = (401, 403, 429)
SEBI = 'https://www.sebi.gov.in/sebiweb/home/HomeAction.do?doListing=yes&sid=3&ssid=20&smid=0'
# what to open for an offer, in turn, until its price, fixed dates and buyer are known: (kind, how many copies)
TURNS = [('opening', 2), ('letter', 2), ('statement', 2), ('announced', 3), ('draft', 2), ('update', 2)]


def both_orders(data: bytes, text: str, notes: list[str]) -> list[str]:
    """The text in the order the file itself has (a newspaper's columns one after the other), then row by row. A scan has one."""
    if data[:4] != b'%PDF' or any(n.startswith('ocr') for n in notes):
        return [text]
    try:
        import pymupdf
        with pymupdf.open(stream=data, filetype='pdf') as pdf:
            return ['\f'.join(p.get_text('text') for p in pdf), text]
    except Exception:  # noqa: BLE001 -- the first reading stands
        return [text]


def read_one(row: dict, download, text_of) -> dict:
    base = {k: row[k] for k in ('event_id', 'symbol', 'isin', 'company', 'file_url', 'stage', 'exchange')} | {'broadcast_at': str(row['broadcast_at']), 'version': tk.VERSION}
    data = download(row['file_url'])
    text, notes = text_of(data, limit=None)
    if len(text.strip()) < 300:
        return {**base, 'status': 'no_text', 'reason': 'the filing is a scan with no text we could read'}
    if any(n.startswith('pages without text') for n in notes):   # rule 8: never half a document
        return {**base, 'status': 'part', 'reason': 'some of the filing’s pages could not be read'}
    return {**base, 'status': 'ok', 'reason': None, **tk.read(both_orders(data, text, notes), row['stage'], row['company'], row['broadcast_at'])}


def _known(reads: list[dict]) -> tuple[bool, bool, bool]:
    ok = [r for r in reads if r and r['status'] == 'ok' and r.get('target') not in ('buyer', 'other')]
    has = lambda k: any(r.get(k) is not None and r[k] == r[k] for r in ok)  # noqa: E731
    return has('price'), any(r.get('firm') is True for r in ok), has('buyer') or any(r['stage'] == 'announced' for r in ok)


def queue(g: pd.DataFrame, have: dict, done: set):
    """The next filing of one offer to open, or None: its price, its fixed dates and its buyer are known, or nothing is left."""
    rows = g.to_dict('records')
    change = next((r for r in rows if r['stage'] == 'change' and r['alike'] < 3 and r['event_id'] not in done), None)
    price, firm, buyer = _known([have.get(r['event_id']) for r in rows])
    ended = rows[0]['ended'] is not pd.NaT and rows[0]['ended'] == rows[0]['ended']
    for kind, n in TURNS:
        if price and (firm or ended) and buyer:
            break
        if kind in ('draft', 'announced') and price and buyer and (kind == 'announced' or ended):
            continue
        if kind == 'update' and firm:
            continue
        for r in rows:
            if r['stage'] == kind and r['alike'] < n:
                if r['event_id'] not in done:
                    return r
                h = have.get(r['event_id']) or {}
                if h.get('status') == 'ok' and h.get('target') not in ('buyer', 'other') and h.get('price') == h.get('price') and h.get('price') is not None:
                    break   # this kind is read: an older copy of it says no more
    return change


def run(ann: pd.DataFrame, old: pd.DataFrame | None, today, download, text_of, sleep=time.sleep, minutes: float = 20, clock=time.monotonic) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """(every reading, the table, the counts)."""
    want = tk.wanted(ann, today)
    have = {r['event_id']: r for r in old.to_dict('records')} if old is not None and len(old) else {}
    done = {e for e, r in have.items() if r.get('version') == tk.VERSION and (r['status'] != 'failed' or (r.get('tries') or 0) >= MAX_TRIES)}
    n = {'filings': len(want), 'offers': want['offer_id'].nunique() if len(want) else 0, 'read': 0, 'failed': 0, 'left_for_next_run': 0, 'refused': {}}
    start, asked = clock(), 0
    for _, g in want.groupby('offer_id', sort=False) if len(want) else []:
        while True:
            row = queue(g[~g['exchange'].isin(n['refused'])], have, done) if (~g['exchange'].isin(n['refused'])).any() else None
            if row is None:
                break
            if clock() - start > minutes * 60:
                n['left_for_next_run'] += 1
                break
            if asked:
                sleep(PAUSE.get(row['exchange'], 5.0))
            asked += 1
            try:
                have[row['event_id']] = {**read_one(row, download, text_of), 'tries': 1}
                n['read'] += 1
            except Exception as exc:  # noqa: BLE001 -- one file failing is written down, and the next is read
                code = getattr(getattr(exc, 'response', None), 'status_code', None)
                if code in REFUSED:
                    n['refused'][row['exchange']] = code
                    continue
                tries = int((have.get(row['event_id']) or {}).get('tries') or 0) + 1
                have[row['event_id']] = {k: row[k] for k in ('event_id', 'symbol', 'isin', 'company', 'file_url', 'stage', 'exchange')} | {
                    'broadcast_at': str(row['broadcast_at']), 'version': tk.VERSION, 'status': 'failed', 'reason': f'the filing could not be downloaded or opened ({code or type(exc).__name__})', 'tries': tries}
                n['failed'] += 1
            done.add(row['event_id'])
    reads = _reads(have)
    table = tk.build(ann, reads, today)
    n['states'] = table['state'].value_counts().to_dict() if len(table) else {}
    n['no_price'] = int(table['price'].isna().sum()) if len(table) else 0
    return reads, table, n


def _reads(have: dict) -> pd.DataFrame:
    reads = pd.DataFrame(list(have.values())).reindex(columns=tk.READ_COLUMNS + ['tries'])
    for c in ('opens', 'closes'):
        reads[c] = pd.to_datetime(reads[c], errors='coerce')
    for c in ('price', 'shares', 'pct', 'amount', 'buyers', 'tries'):
        reads[c] = pd.to_numeric(reads[c], errors='coerce')
    for c in ('firm', 'conditional', 'approvals'):
        reads[c] = reads[c].astype('boolean').astype(object).where(reads[c].notna(), None)
    return reads


def announcements(r2, today, securities: pd.DataFrame, about=tk.OFFER, months: int = MONTHS_BACK, both: bool = False) -> pd.DataFrame:
    """BSE's announcements that speak of an offer, and NSE's for a company BSE does not list, with today's ISIN and the site's symbol. `both`: also NSE's of a day on which
    BSE has none for the company (the two are often headed differently: ASMS's rights terms of 23 Dec 2026 say "rights" only on NSE)."""
    from clean_writer import read_parquet
    from coming_offers import _more
    s = securities.dropna(subset=['isin'])
    code = s['bse_code'].astype('string').str.replace(r'\.0$', '', regex=True)
    ids = {c: (i, sym if isinstance(sym, str) else c) for c, i, sym in zip(code, s['isin'], s['nse_symbol']) if isinstance(c, str)}
    only_nse = {sym: i for c, i, sym in zip(code, s['isin'], s['nse_symbol']) if (both or not isinstance(c, str)) and isinstance(sym, str)}
    out = []
    for m in pd.period_range(pd.Timestamp(today) - pd.DateOffset(months=months), today, freq='M'):
        b = read_parquet(r2, f'archive/announcements/bse/year={m.year}/month={m.month:02d}.parquet')
        if b is not None and len(b):
            b = b[(b['subject'].fillna('').astype(str) + ' ' + b['headline'].fillna('').astype(str) + ' ' + b['subcategory'].fillna('').astype(str)).str.contains(about)]
            k = b['bse_code'].astype(str)
            out.append(pd.DataFrame({'event_id': b['event_id'], 'symbol': k.map(lambda c: ids.get(c, (None, c))[1]), 'isin': k.map(lambda c: ids.get(c, (None, c))[0]), 'company': b['company'],
                                     # "<Company> Ltd - 532648 - Public Announcement - Open Offer": the heading without the name
                                     'subject': b['subject'].fillna('').astype(str).str.replace(r'^.*? - \d{6} - ', '', regex=True), 'text': b['subcategory'].fillna('').astype(str) + ' ' + b['headline'].fillna('').astype(str) + ' ' + b['raw_json'].map(_more),
                                     'file_url': b['file_url'], 'broadcast_at': b['broadcast_at'].astype(str).str[:19], 'exchange': 'bse'}))
        a = read_parquet(r2, f'archive/announcements/nse/year={m.year}/month={m.month:02d}.parquet')
        if a is not None and len(a):
            a = a[a['symbol'].isin(only_nse) & (a['subject'].fillna('').astype(str) + ' ' + a['text'].fillna('').astype(str)).str.contains(about)]
            out.append(a.assign(isin=a['symbol'].map(only_nse), broadcast_at=a['broadcast_at'].astype(str).str[:19], exchange='nse')[tk.ANN])
    if not out:
        raise SystemExit('no announcements in the archive for the window: nothing written')
    x = pd.concat(out, ignore_index=True).drop_duplicates('event_id')
    return one_a_day(x) if both else x


def one_a_day(x: pd.DataFrame) -> pd.DataFrame:
    """Without NSE's copy on a day BSE has a filing of the same company."""
    day = x['symbol'].astype(str) + x['broadcast_at'].astype(str).str[:10]
    return x[x['exchange'].ne('nse') | ~day.isin(set(day[x['exchange'].eq('bse')]))].reset_index(drop=True)


def sebi_offers(get, securities: pd.DataFrame, today) -> tuple[pd.DataFrame, list[str]]:
    """(SEBI's own copies of the newest 25 offers' documents in the shape of announcements, the offers whose company we could not place)."""
    names = {}
    for r in securities.dropna(subset=['isin']).to_dict('records'):
        code = re.sub(r'\.0$', '', str(r['bse_code'])) if r.get('bse_code') else None
        for c in ('name', 'display_name'):
            names.setdefault(_key(r.get(c)), (r['isin'], r['nse_symbol'] if isinstance(r.get('nse_symbol'), str) else code))
    page, out, lost = get(SEBI), [], []
    for d, url, name in re.findall(r"<td>([A-Z][a-z]{2} \d{2}, \d{4})</td>\s*<td>\s*<a href=[\"'](https://www\.sebi\.gov\.in/filings/[^\"']+)[\"'][^>]*title=[\"'](.*?)[\"']", page, re.S):
        name, day = html.unescape(name).strip(), pd.to_datetime(d, format='%b %d, %Y')
        who = names.get(_key(name))
        if who is None or who[1] is None:
            lost.append(name)
            continue
        for doc in sorted(set(re.findall(r"https://www\.sebi\.gov\.in/sebi_data/[^\"'#&]*?\.pdf", get(url)))):
            out.append({'event_id': 'sebi:' + doc.rsplit('/', 1)[1], 'symbol': who[1], 'isin': who[0], 'company': name, 'subject': 'Open Offer, ' + _document(doc.rsplit('/', 1)[1]), 'text': '', 'file_url': doc, 'broadcast_at': str(day), 'exchange': 'sebi'})
    return pd.DataFrame(out, columns=tk.ANN), lost


def _key(name) -> str:
    return re.sub(r'\W+', '', re.sub(r'\b(?:limited|ltd|the)\b\.?|\(india\)', '', str(name or '').lower()))


def _document(file: str) -> str:
    f = file.replace('%20', ' ').lower()
    return 'Corrigendum' if re.search(r'corrig|[-_ ]cpa', f) else 'Draft Letter of Offer' if re.search(r'dlo|draft|letter', f) else 'Detailed Public Statement' if re.search(r'dps|[-_ ]dp_|statement', f) else 'Public Announcement'


def second_copies(table: pd.DataFrame, sebi: pd.DataFrame, today) -> pd.DataFrame:
    """SEBI's documents of the companies whose offer the exchanges' filings left without a price, or did not show at all."""
    if sebi.empty:
        return sebi
    priced = set(table.loc[table['price'].notna(), 'symbol']) if len(table) else set()
    return sebi[~sebi['symbol'].isin(priced)]


def joined(ann: pd.DataFrame, more: pd.DataFrame, table: pd.DataFrame) -> pd.DataFrame:
    """SEBI dates a document by the day it lists it, which can be before the exchange's filing of the same offer: each is put into the
    offer that is there (the moment after its last filing), else it makes its own."""
    if more.empty:
        return ann
    last = ann.assign(_t=pd.to_datetime(ann['broadcast_at'], errors='coerce', format='mixed')).groupby('symbol')['_t'].max()
    have = set(table['symbol']) if len(table) else set()
    at = [str(last[s] + pd.Timedelta(seconds=1)) if s in have and s in last.index else t for s, t in zip(more['symbol'], more['broadcast_at'])]
    return pd.concat([ann, more.assign(broadcast_at=at)], ignore_index=True)


def main() -> int:
    import requests
    from announcement_sample import UA, download, text_of
    from clean_writer import put, put_parquet, read_parquet
    from r2_writer import r2_client
    r2, today = r2_client(), datetime.now(IST).date()
    minutes = float(os.environ.get('TAKEOVER_MINUTES') or 20)
    sec = read_parquet(r2, 'clean/current/securities.parquet')
    ann = announcements(r2, today, sec)
    reads, table, n = run(ann, read_parquet(r2, READS_KEY), today, download, text_of, minutes=minutes)
    try:
        def page(url: str) -> str:
            time.sleep(PAUSE['sebi'])
            r = requests.get(url, headers={'User-Agent': UA}, timeout=(15, 60))
            r.raise_for_status()
            return r.text
        sebi, n['sebi_company_not_placed'] = sebi_offers(page, sec, today)
        have = set(table['symbol']) if len(table) else set()
        n['sebi_offers'], n['sebi_not_in_our_table'] = int(sebi['symbol'].nunique()), sorted(set(sebi['symbol']) - have)
        more = second_copies(table, sebi, today)
        if len(more):
            _, _, n['sebi_copies'] = reads, table, m = run(joined(ann, more, table), reads, today, download, text_of, minutes=10)
            n['no_price'], n['states'] = m['no_price'], m['states']
    except Exception as exc:  # noqa: BLE001 -- SEBI is the second copy: the exchanges' readings are written without it
        n['sebi_failed'] = f'{type(exc).__name__}: {str(exc)[:80]}'
    put_parquet(r2, READS_KEY, reads)
    put_parquet(r2, CLEAN_KEY, table)
    put(r2, f'clean/reports/takeover_offers/{today}.json', json.dumps(n, indent=2, default=str).encode(), 'application/json')
    print(json.dumps(n, indent=2, default=str))
    show = table[table['state'].ne('closed')] if len(table) else table
    with pd.option_context('display.width', 250, 'display.max_rows', 200):
        print(show[['symbol', 'state', 'stage', 'announced_on', 'price', 'shares', 'pct', 'opens', 'closes', 'dates_firm', 'conditional', 'approvals', 'read', 'reason']].to_string(index=False) if len(show) else 'no offer ahead')
    for x, code in n['refused'].items():
        print(f'{x} refused a file ({code}): stopped asking; the rest is read on the next run')
    return 1 if n['refused'] else 0


if __name__ == '__main__':
    raise SystemExit(main())
