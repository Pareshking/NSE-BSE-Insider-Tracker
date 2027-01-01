"""Rights issues and offers to leave the exchange, as announced (read only, 2 Jan 2027). Logs are public: no person's name (`masked`).

    OFFERS_HEADS:rights:2026-10        every heading since that month, a line each
    OFFERS_TEXT:symbols+:words+:width  what the newest filings of a company say around the words
"""
from __future__ import annotations

import re

import pandas as pd

ABOUT = {'rights': re.compile(r'rights? issue|issue of .{0,60}\brights\b|rights entitlement|rights equity', re.I), 'delisting': re.compile(r'delist', re.I)}


# words of a filing's own headings: a run of capitalised words made of these alone is no name
VOC = set("""rights right issue issues equity share shares record date dates price opening closing open close opens closes last on off market renunciation period entitlement entitlements ratio letter of offer offers draft size
terms payment application allotment call first final board meeting outcome intimation for the and or by to in from with announcement public detailed initial post exit floor discovered delisting voluntary delist bid bidding bids
counter indicative book building process reverse fixed acquirer acquirers promoter promoters shareholders shareholder total amount per face value premium security securities committee regulation regulations sebi lodr bse nse stock
exchange exchanges limited exchange manager schedule activity activities tentative number basis credit trading commence commencement finalisation finalization listing expected day time monday tuesday wednesday thursday friday saturday
sunday january february march april may june july august september october november december company companies directors eligible paid up partly fully paid-up approval approved principle revised extension extended withdrawal success
successful failure outstanding before after assuming full subscription details type issued particulars general updates update disclosure submission notice newspaper advertisement publication corrigendum addendum re res asba scsb
isin rs inr crore crores lakh lakhs under pursuant no reg sr sl nature purpose postal ballot special resolution results scheme substantial acquisition takeovers target residual facility specified clearing corporation""".split())


def masked(text: str) -> str:
    import blind_wide as b
    t = re.sub(r'\s+', ' ', text)
    for rx, w in b.HIDE:
        t = rx.sub(w, t)
    ok = lambda run: all(re.sub(r"[^a-z-]", '', x.lower()) in VOC or not re.sub(r'[^A-Za-z]', '', x) for x in run.split())  # noqa: E731
    return re.sub(r'\b[A-Z][A-Za-z.&-]*(?:\s+(?:[A-Z][A-Za-z.&-]*|of|and|for|the|to|in|on|&))*', lambda m: m[0] if ok(m[0]) else ' '.join(x if x.lower() in VOC or x.islower() else '~' for x in m[0].split()), t)


def rows(r2, about: str, since: str) -> pd.DataFrame:
    from clean_writer import list_keys, read_parquet
    out = []
    for ex, code in (('nse', 'symbol'), ('bse', 'bse_code')):
        for k in sorted(k for k in list_keys(r2, f'archive/announcements/{ex}/') if k.endswith('.parquet')):
            y, m = re.search(r'year=(\d{4})/month=(\d\d)', k).groups()
            if f'{y}-{m}' < since:
                continue
            d = read_parquet(r2, k)
            if d is None or not len(d):
                continue
            said = d['subject'].fillna('').astype(str) + ' | ' + d.get('subcategory', pd.Series('', index=d.index)).fillna('').astype(str) + ' | ' + (d['headline'] if 'headline' in d else d['text']).fillna('').astype(str)
            out.append(d.assign(said=said.str.replace(r'^.*? - \d{6} - ', '', regex=True), code=d[code].astype(str), ex=ex).loc[said.str.contains(ABOUT[about.lower()]), ['ex', 'code', 'company', 'said', 'file_url', 'broadcast_at']])
    return pd.concat(out, ignore_index=True)


def heads(r2, about: str, since: str = '2026-11', n: str = '400') -> int:
    x = rows(r2, about, since).sort_values(['ex', 'code', 'broadcast_at'])
    print(len(x), 'filings;', x.groupby('ex')['code'].nunique().to_dict(), 'companies')
    for r in x.head(int(n)).to_dict('records'):
        print(r['ex'], r['code'], str(r['broadcast_at'])[:10], '|', masked(r['said'])[:190])
    return 0


def texts(r2, about: str, codes: str, words: str, width: str = '300', since: str = '2026-09', files: str = '3') -> int:
    import time

    from announcement_sample import download, text_of
    x = rows(r2, about, since)
    for c in codes.split('+'):
        g = x[x['code'].eq(c) & x['file_url'].notna()].sort_values('broadcast_at', ascending=False).drop_duplicates('file_url').head(int(files))
        for r in g.to_dict('records'):
            time.sleep(5)
            try:
                t, notes = text_of(download(r['file_url']), limit=None)
            except Exception as exc:  # noqa: BLE001
                print('##', c, type(exc).__name__)
                continue
            t, last = masked(t), -1
            print(f'\n## {c} {str(r["broadcast_at"])[:10]} {masked(r["said"])[:120]} | {len(t)} letters {notes[:2]}')
            for m in re.finditer('|'.join(words.split('+')), t, re.I):
                if m.start() >= last:
                    w = t[max(0, m.start() - 60):m.start() + int(width)]
                    if re.search(r'\d', w):
                        print('   ·', w)
                        last = m.start() + int(width)
    return 0


def trial(r2, part: str = '0', parts: str = '1', minutes: str = '20', kind: str = '', only: str = '') -> int:
    """A share of the offers read as the nightly run would, nothing written."""
    from datetime import datetime

    import holder_offers as h
    from announcement_sample import download, text_of
    today = datetime.now(h.IST).date()
    ann, totals, buy_by, past, gone, listed = h.inputs(r2, today)
    st = h.ho.staged(ann, today)
    print(st.groupby(['kind', 'stage']).size().to_string())
    if kind:
        ann = ann[ann['event_id'].isin(st.loc[st['kind'].eq(kind.lower()), 'event_id'])]
    if only:
        ann = ann[ann['symbol'].astype(str).isin(only.split('+'))]
        print(st[st['symbol'].astype(str).isin(only.split('+'))][['symbol', 'isin', 'exchange', 'broadcast_at', 'stage', 'offer_id', 'ended']].assign(file=lambda x: x.index.map(st['file_url'].notna())).to_string(index=False))
    nse = set(ann.loc[ann['exchange'].eq('nse'), 'symbol'])      # NSE is never asked by two at once: its files all go to the first share
    mine = sorted(set(ann['symbol'].astype(str)) - nse)[int(part)::int(parts)] + (sorted(nse) if part == '0' else [])
    reads, table, n = h.run(ann[ann['symbol'].isin(mine)], None, today, download, text_of, totals, buy_by, gone, listed, minutes=float(minutes))
    print(n, len(past), 'finished')
    print(h.show(table))
    with pd.option_context('display.width', 260, 'display.max_rows', 400):
        print(reads[['symbol', 'stage', 'status', 'price', 'price_is', 'pay_now', 'new', 'held', 'shares', 'record_date', 'opens', 'sell_by', 'closes', 'result', 'broadcast_at']].sort_values(['symbol', 'broadcast_at']).to_string(index=False))
    return 0
