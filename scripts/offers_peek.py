"""Rights issues and offers to leave the exchange, as announced (read only, 2 Jan 2027). Logs are public: no person's name (`takeover_peek.masked`).

    OFFERS_HEADS:rights:2026-10        every heading since that month, a line each
    OFFERS_TEXT:symbols+:words+:width  what the newest filings of a company say around the words
"""
from __future__ import annotations

import re

import pandas as pd

ABOUT = {'rights': re.compile(r'rights? issue|issue of .{0,60}\brights\b|rights entitlement|rights equity', re.I), 'delisting': re.compile(r'delist', re.I)}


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
    from takeover_peek import masked
    x = rows(r2, about, since).sort_values(['ex', 'code', 'broadcast_at'])
    print(len(x), 'filings;', x.groupby('ex')['code'].nunique().to_dict(), 'companies')
    for r in x.head(int(n)).to_dict('records'):
        print(r['ex'], r['code'], str(r['broadcast_at'])[:10], '|', masked(r['said'])[:190])
    return 0


def texts(r2, about: str, codes: str, words: str, width: str = '300', since: str = '2026-09', files: str = '3') -> int:
    import time

    from announcement_sample import download, text_of
    from takeover_peek import masked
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
