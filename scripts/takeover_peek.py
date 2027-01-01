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
