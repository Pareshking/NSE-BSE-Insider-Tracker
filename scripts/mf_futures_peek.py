"""MF_FUTURES:house:month[:month...] (27 Dec 2026): how one house files its stock futures, from the raw files stored. Read-only.

Per file: what `mf_holdings.hedges` reads, the equity rows with a negative quantity, and, sheet by sheet for the sheets with most futures
words, the lines around them, so a changed layout (ABSL from April 2026) shows as filed."""
from __future__ import annotations

import json
import re

WORD = re.compile(r'futures?|\bfut\b|\bshort\b|derivativ|\$\$|hedg', re.I)


def run(r2, amc: str, months: list[str], sheets_shown: int = 2, lines_shown: int = 16) -> int:
    from clean_writer import get, get_blob, list_keys
    from insiders_clean import mf_holdings as mh
    recs = []
    for k in list_keys(r2, f'raw_v2/amc/{amc}/portfolio_month/fetches/'):
        if k.endswith('.json'):
            r = json.loads(get(r2, k))
            if (r.get('covers') or {}).get('month') in months and r.get('http_status') == 200:
                recs.append(r)
    seen = set()
    for r in sorted(recs, key=lambda r: (r['covers']['month'], r['fetched_at_utc'])):
        if r['sha256'] in seen:
            continue
        seen.add(r['sha256'])
        name = r['url'].split('?')[0].rsplit('/', 1)[-1]
        body = get_blob(r2, r['blob_key'])
        try:
            rows, _ = mh.parse_workbook(body, name)
            hg, rep = mh.hedges(body, name)
        except Exception as e:  # noqa: BLE001
            print('not parsed', name, type(e).__name__, e)
            continue
        eq = rows[mh.is_equity(rows['isin'])]
        print(f'\n=== {r["covers"]["month"]} {name} equity rows {len(eq)}, negative {int(eq["quantity"].lt(0).sum())}, no quantity {int(eq["quantity"].isna().sum())}; hedges {rep}')
        print(eq[eq['quantity'].lt(0)].head(5).to_string())
        found = []
        for wb, data in mh._books(body, name):
            for sh, rs in mh._sheets(wb, data):
                at = [i for i, x in enumerate(rs) if any(WORD.search(str(c)) for c in x if c is not None)]
                if at:
                    found.append((len(at), sh, rs, at))
        for n, sh, rs, at in sorted(found, key=lambda t: -t[0])[:sheets_shown]:
            print(f'-- sheet {sh}: {n} lines with futures words of {len(rs)}')
            show = sorted({j for i in (at[:lines_shown] + at[-4:]) for j in (i - 1, i, i + 1) if 0 <= j < len(rs)})
            for j in show[:lines_shown * 3]:
                print(f'   {j}: ' + ' | '.join(str(c)[:60] for c in rs[j] if c is not None and str(c).strip()))
    return 0
