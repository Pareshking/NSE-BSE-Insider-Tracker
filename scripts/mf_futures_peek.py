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


def files(r2, amc: str, months: list[str]) -> int:
    """MF_FILES:house:month[:month...]: every raw file stored for the house-months: its schemes with their equity value, and each sheet not
    read with its first lines. Shows a scheme's file that never came, or a title read as the scheme's name."""
    from clean_writer import get, get_blob, list_keys
    from insiders_clean import mf_holdings as mh
    recs = [json.loads(get(r2, k)) for k in list_keys(r2, f'raw_v2/amc/{amc}/portfolio_month/fetches/') if k.endswith('.json')]
    recs = [r for r in recs if (r.get('covers') or {}).get('month') in months]
    seen = set()
    for r in sorted(recs, key=lambda r: (r['covers']['month'], r['fetched_at_utc'])):
        print(f'\n=== {amc} {r["covers"]["month"]} {r["fetched_at_utc"][:16]} http {r.get("http_status")} {r["url"][:170]}')
        if r.get('http_status') != 200 or r['sha256'] in seen:
            continue
        seen.add(r['sha256'])
        body, name = get_blob(r2, r['blob_key']), r['url'].split('?')[0].rsplit('/', 1)[-1]
        try:
            rows, rep = mh.parse_workbook(body, name)
        except Exception as e:  # noqa: BLE001
            print('   not parsed:', type(e).__name__, e, body[:12])
            continue
        eq = rows[mh.is_equity(rows['isin'])]
        v = (eq.groupby(['sheet', 'scheme'])['value_lakh'].sum() / 100).round(0).sort_values(ascending=False)
        print('   ', {k: rep[k] for k in ('sheets', 'sheets_read', 'skipped')}, '; '.join(f'{a}/{b[:50]} {x:,.0f}' for (a, b), x in v.head(12).items()))
        n = 0
        for wb, data in mh._books(body, name):
            for sh, rs in mh._sheets(wb, data):
                if n < 3 and (mh.parse_rows(sh, rs)[1] or n == 0):
                    n += 1
                    print(f'    sheet {sh}: {mh.parse_rows(sh, rs)[1] or "read"}: ' + ' // '.join(' | '.join(str(c)[:70] for c in x if c is not None and str(c).strip()) for x in rs[:8])[:600])
    return 0


def twice(r2) -> int:
    """MF_TWICE: house-months whose raw store holds one file at two or more addresses, and the archived scheme rows that repeat a holding
    (same scheme, company and shares), which is what counting such a file twice, or a scheme from two files, would leave."""
    from collections import defaultdict
    from concurrent.futures import ThreadPoolExecutor

    from clean_writer import get, list_keys, read_parquet
    keys = [k for k in list_keys(r2, 'raw_v2/amc/') if '/portfolio_month/fetches/' in k and k.endswith('.json')]
    with ThreadPoolExecutor(32) as pool:
        recs = [(k.split('/')[2], json.loads(b)) for k, b in zip(keys, pool.map(lambda k: get(r2, k), keys)) if b]
    by = defaultdict(set)
    for amc, r in recs:
        if r.get('http_status') == 200:
            by[(amc, (r.get('covers') or {}).get('month'), r['sha256'])].add(r['url'])
    same = {k: v for k, v in by.items() if len(v) > 1}
    print(f'{len(keys)} fetches; files stored under two or more addresses: {len(same)}')
    for (amc, m, _), urls in sorted(same.items(), key=lambda x: (x[0][0], str(x[0][1]))):
        print(f'  {amc} {m} {len(urls)} addresses: {sorted(urls)[0].rsplit("/", 1)[-1][:90]}')
    import mf_portfolios as mp
    pre = mp.SCHEME_ARCHIVE
    print('archived scheme rows: house-month, holdings repeated under one scheme or under two scheme names with the same shares')
    for k in sorted(list_keys(r2, pre)):
        if not k.endswith('.parquet'):
            continue
        d = read_parquet(r2, k)
        q = next((c for c in ('quantity', 'qty', 'shares') if c in d), None)
        if q is None:
            print('  no share column in', k, list(d.columns))
            continue
        d = d[d[q].abs() > 0]
        name = 'scheme' if 'scheme' in d else 'scheme_key'
        # two schemes with the same book: at least five holdings, all the same shares
        sig = d.sort_values('isin').groupby(name).apply(lambda g: (len(g), tuple(zip(g['isin'], g[q]))), include_groups=False)
        rep = [list(v.index) for _, v in sig.groupby(sig) if len(v) > 1 and v.iloc[0][0] >= 5]
        if rep:
            print('  ', k[len(pre):], '; '.join(' = '.join(x)[:160] for x in rep))
    return 0


def link(urls: list[str]) -> int:
    """MF_LINK:address ...: a fund house's file by its link: does it open from here, its sheets and first lines, and what the reader makes of
    it. Nothing is stored. For a file that may stand in for a month's portfolio (Baroda BNP's "Portfolio Holdings and Exposure")."""
    import time

    import mf_portfolios as mp
    from insiders_clean import mf_holdings as mh
    for u in urls:
        name, body = u.split('?')[0].rsplit('/', 1)[-1], None
        for n in range(3):
            try:
                body, _, status = mp._download(u, timeout=40)
                print(f'\n=== {name} http {status} {len(body)} bytes')
                break
            except Exception as e:  # noqa: BLE001
                print(f'=== {name} try {n + 1}: {type(e).__name__}: {str(e)[:160]}')
                time.sleep(5)
        if not body or status != 200:
            continue
        for wb, data in mh._books(body, name):
            sheets = list(mh._sheets(wb, data))
            print(f'  {len(sheets)} sheets:', [s for s, _ in sheets][:60])
            for sh, rs in sheets[:3]:
                print(f'  -- {sh}: {len(rs)} lines; reader says: {mh.parse_rows(sh, rs)[1] or "read"}')
                for x in rs[:14]:
                    print('    ', ' | '.join(str(c)[:45] for c in x if c is not None and str(c).strip())[:300])
        rows, rep = mh.parse_workbook(body, name)
        print('  read:', len(rows), 'lines', {k: rep[k] for k in ('sheets', 'sheets_read', 'skipped')})
    return 0
