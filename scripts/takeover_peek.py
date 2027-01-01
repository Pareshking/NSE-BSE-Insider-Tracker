"""Open offers (takeovers) as filed: the stored announcements that speak of one, and the terms in the filings. Read-only, in Clean peek:
`TAKEOVER_LIST`, `TAKEOVER_TEXT:n:m` (the nth to mth filing). No person's name is printed (`blind_wide.tells`)."""
from __future__ import annotations

import re

import pandas as pd

ASK = re.compile(r'open offer|detailed public statement|letter of offer|post[ -]offer|pre[ -]offer|offer opening public|independent director.{0,30}committee|committee of independent director|3\(1\)|public announcement', re.I)


def rows(r2) -> pd.DataFrame:
    from clean_writer import list_keys, read_parquet
    out = []
    for ex, code in (('nse', 'symbol'), ('bse', 'bse_code')):
        keys = sorted(k for k in list_keys(r2, f'archive/announcements/{ex}/') if k.endswith('.parquet'))
        print(ex, len(keys), 'months', keys[0][-30:], keys[-1][-30:])
        for k in keys[-16:]:
            d = read_parquet(r2, k)
            if d is None or not len(d):
                continue
            said = d['subject'].fillna('').astype(str) + ' | ' + (d['headline'] if 'headline' in d else d['text']).fillna('').astype(str)
            d = d.assign(said=said, code=d[code].astype(str), ex=ex, sub=d['subcategory'] if 'subcategory' in d else d['subject'], cat=d['category'] if 'category' in d else '')
            out.append(d.loc[said.str.contains(ASK), ['ex', 'code', 'company', 'cat', 'sub', 'said', 'file_url', 'broadcast_at']])
    return pd.concat(out, ignore_index=True)


def listed(r2) -> int:
    x = rows(r2)
    x['m'] = x['broadcast_at'].astype(str).str[:7]
    x = x[~x['said'].str.contains(r'buy ?-?back|rights issue|rights entitlement|delisting|\bIPO\b', case=False)]
    print(x.groupby(['ex', 'm']).size().unstack(0).to_string())
    print(x.groupby(['ex', 'cat', 'sub'], dropna=False).size().sort_values(ascending=False).head(45).to_string())
    b = x[x['ex'].eq('bse')]
    head = b['said'].str.split(' | ', regex=False).str[0].str.replace(r'^.*? - \d{6} - ', '', regex=True).str[:70]
    print(head.value_counts().head(70).to_string())
    for who in ('532648', '533758', '500870', '542773', '543992', '526247'):
        g = b[b['code'].eq(who)].sort_values('broadcast_at')
        for r in g.to_dict('records'):
            print(who, str(r['broadcast_at'])[:16], r['sub'], '|', re.sub(r'^.*? - \d{6} - ', '', r['said'])[:230])
    return 0


KINDS = [('ID', r'recommendation|independent directors|\bIDC\b|committee of ID'), ('CORR', r'corrigend|addendum'), ('POST', r'post[ -]?offer'), ('WITHDRAWN', r'withdraw'), ('PRE', r'pre[ -]?offer|offer opening'),
         ('DLOF', r'draft letter of offer'), ('LOF', r'letter of offer'), ('DPS', r'detailed public statement'), ('PA', r'public announ?cement')]
COMPANY = r'(?:Limited|Ltd\.?|LLP|Private|Pvt\.?|Inc\.?|Corporation|Plc|PLC|GmbH|B\.V\.|N\.V\.|S\.A\.|Pte\.?|LLC|L\.P\.|Bank|Company|Fund|Holdings?|AG|AB)'
TERMS = re.compile(r'offer price|price of|tendering period|identified date|voting share capital|share purchase agreement|subscription agreement|preferential|approval|conditional|minimum level|tendered|accepted|acquirers?\b', re.I)


def kind(head: str) -> str | None:
    return next((k for k, rx in KINDS if re.search(rx, head, re.I)), None)


def masked(text: str) -> str:
    import blind_wide as b
    t = re.sub(r'\s+', ' ', text)
    for rx, w in b.HIDE:
        t = rx.sub(w, t)
    return re.sub(r'\b[A-Z][A-Za-z.&]*(?:\s+(?:[A-Z][A-Za-z.&]*|of|and|&))*\s+[A-Z][A-Za-z.]*', lambda m: m[0] if re.search(COMPANY + r'$', m[0]) or re.fullmatch(
        r'(?:(?:The|Open|Offer|Price|Size|Period|Date|Equity|Shares?|Voting|Share|Capital|Public|Shareholders?|Tendering|Identified|Target|Company|Acquirers?|Letter|Of|Detailed|Statement|Draft|SEBI|SAST|Regulations?|Rs|INR|Purchase|Agreement|Emerging|Expanded|Total|Statutory|Approvals?|Working|Days?|January|February|March|April|May|June|July|August|September|October|November|December|Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday|of|and|Number|Nature|Activity|Last|Closing|Opening|Commencement|Cash|Crores?|Lakhs?|Rupees|Only|PAC|PACs|No|Sr|S|BSE|NSE)\s*)+', m[0]) else '~', t)


def texts(r2, codes: str, kinds: str = 'PA+DPS', n: str = '14') -> int:
    import time
    from announcement_sample import download, text_of
    x = rows(r2)
    x = x[x['ex'].eq('bse') & x['code'].isin(codes.split('+'))]
    x = x.assign(head=x['said'].str.split(' | ', regex=False).str[0])
    x['kind'] = [kind(h) or kind(s) for h, s in zip(x['head'], x['said'])]
    for c in codes.split('+'):
        for k in kinds.split('+'):
            g = x[x['code'].eq(c) & x['kind'].eq(k) & x['file_url'].notna()].sort_values('broadcast_at')
            if not len(g):
                print(f'## {c} {k}: none')
                continue
            r = g.iloc[-1]
            time.sleep(5)
            try:
                t, notes = text_of(download(r['file_url']), limit=None)
            except Exception as exc:  # noqa: BLE001
                print(f'## {c} {k}: {type(exc).__name__} {str(exc)[:80]}')
                continue
            t = masked(t)
            print(f'\n## {c} {k} {str(r["broadcast_at"])[:10]} {len(t)} letters {notes[:2]}')
            last, shown = -1, 0
            for m in TERMS.finditer(t):
                if m.start() < last or shown >= int(n):
                    continue
                w = t[max(0, m.start() - 60):m.start() + 300]
                if re.search(r'\d', w):
                    print('   ·', w)
                    last, shown = m.start() + 300, shown + 1
    return 0


def trial(r2, part: str, parts: str, minutes: str = '25') -> int:
    """A share of the offers read as the nightly run would, nothing written: the table, and for each reading what it gave."""
    from datetime import datetime
    import requests
    import takeover_offers as to
    from announcement_sample import UA, download, text_of
    from clean_writer import read_parquet
    today, sec = datetime.now(to.IST).date(), read_parquet(r2, 'clean/current/securities.parquet')
    ann = to.announcements(r2, today, sec)
    w = to.tk.wanted(ann, today)
    print(len(ann), 'announcements,', w['offer_id'].nunique(), 'offers to read;', w['stage'].value_counts().to_dict())
    nse = set(w.loc[w['exchange'].eq('nse'), 'symbol'])   # NSE is never asked by two at once: all of its files go to the first share
    mine = sorted(set(w['symbol']) - nse)[int(part)::int(parts)] + (sorted(nse) if part == '0' else [])
    ann = ann[ann['symbol'].isin(mine)]
    reads, table, n = to.run(ann, None, today, download, text_of, minutes=float(minutes))
    print(n)
    if part == '0':
        sebi, lost = to.sebi_offers(lambda u: requests.get(u, headers={'User-Agent': UA}, timeout=60).text, sec, today)
        print('SEBI', sebi['symbol'].nunique(), 'placed; not placed', lost, '; not among ours', sorted(set(sebi['symbol']) - set(w['symbol'])))
    with pd.option_context('display.width', 300, 'display.max_rows', 300):
        print(table[['symbol', 'state', 'stage', 'announced_on', 'price', 'shares', 'pct', 'buyers', 'opens', 'closes', 'dates_firm', 'conditional', 'approvals', 'last_filed_on', 'reason']].assign(buyer=table['buyer'].notna()).to_string(index=False))
        print(reads[['symbol', 'stage', 'exchange', 'status', 'price', 'shares', 'pct', 'checked', 'target', 'opens', 'closes', 'firm', 'broadcast_at']].sort_values(['symbol', 'broadcast_at']).to_string(index=False))
    return 0


def find(r2, codes: str, kinds: str, words: str, width: str = '160') -> int:
    """What a filing says around given words (joined by +), in the file's own order and row by row; and every heading of the company's."""
    import time
    import takeover_offers as to
    from announcement_sample import download, text_of
    x = rows(r2)
    x = x[x['code'].isin(codes.split('+'))].sort_values('broadcast_at')
    x['kind'] = [to.tk.stage_of(re.sub(r'^.*? - \d{6} - ', '', s.split(' | ')[0]), s.split(' | ', 1)[1]) for s in x['said']]
    for c, g in x.groupby('code'):
        for r in g.to_dict('records'):
            print('#', c, r['ex'], str(r['broadcast_at'])[:10], r['kind'], '|', masked(re.sub(r'^.*? - \d{6} - ', '', r['said']))[:150])
        for k in kinds.lower().split('+'):
            h = g[g['kind'].eq(k) & g['file_url'].notna()]
            if not len(h):
                continue
            time.sleep(5)
            data = download(h.iloc[-1]['file_url'])
            text, notes = text_of(data, limit=None)
            for o, t in enumerate(to.both_orders(data, text, notes)):
                t = masked(t)
                print(f'## {c} {k} order {o}', notes[:2])
                for w in words.split('+'):
                    for m in list(re.finditer(w, t, re.I))[:4]:
                        print('   ·', t[max(0, m.start() - 60):m.end() + int(width)])
    return 0
