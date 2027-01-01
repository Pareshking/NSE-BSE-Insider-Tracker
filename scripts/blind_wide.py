"""Whole days and whole files, drawn at random, against our tables (blind sample, owner, 1 Jan 2027). Writes nothing.

`BLIND_DEALS:SEED` in Clean peek: trading days drawn at random, every bulk and block deal of that day asked from NSE and BSE afresh, set beside
`deals` both ways. `BLIND_FUNDS:SEED`: a month drawn at random for every fund house (and a second for most), its own file read by code that shares
nothing with `insiders_clean/mf_holdings.py`, every equity line beside the archive, both ways. Companies, dates and figures only, never a client's name."""
from __future__ import annotations

import csv
import io
import json
import random
import re
import warnings
import zipfile
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime

import pandas as pd

DAYS = 15


def _num(x):
    try:
        v = float(str(x).replace(',', '').strip())
    except ValueError:
        return None
    return None if v != v else v


def _read(r2, key):
    import clean_writer as cw
    return pd.read_parquet(io.BytesIO(r2.get_object(Bucket=cw.BUCKET, Key=key)['Body'].read()))


# --- deals ------------------------------------------------------------------------------------------------------------

def nse_rows(body: bytes) -> list[dict]:
    rows = []
    for r in csv.DictReader(io.StringIO(body.decode('utf-8-sig'))):
        r = {re.sub(r'[^a-z]', '', k.lower()): (v or '').strip() for k, v in r.items() if k}
        price = next((v for k, v in r.items() if 'price' in k), '')
        rows.append({'code': r['symbol'], 'who': r['clientname'], 'side': r['buysell'].upper()[:1], 'q': _num(r['quantitytraded']), 'p': _num(price)})
    return rows


def bse_rows(got: list[dict]) -> list[dict]:
    return [{'code': str(r['SCRIP_CODE']).strip(), 'who': str(r.get('CLIENT_NAME') or ''), 'side': {'P': 'B'}.get(str(r['TRANSACTION_TYPE']).strip().upper()[:1], str(r['TRANSACTION_TYPE']).strip().upper()[:1]),
             'q': _num(r['QUANTITY']), 'p': _num(r['PRICE'])} for r in got]


def who(name: str) -> str:
    return re.sub(r'[^A-Z0-9]', '', name.upper())


def day_lines(bulk: list[dict], block: list[dict]) -> dict:
    """{(code, client, side): (quantity, mean price, round trip)}: a client's day. Bulk holds the whole day, block trades included, so the
    larger of the two lists stands."""
    out = {}
    for rows in (bulk, block):
        d = defaultdict(lambda: [0.0, 0.0])
        for r in rows:
            k = (r['code'], who(r['who']), r['side'])
            d[k][0] += r['q'] or 0
            d[k][1] += (r['q'] or 0) * (r['p'] or 0)
        for k, v in d.items():
            if k not in out or v[0] > out[k][0]:
                out[k] = v
    return {k: (q, v / q if q else 0, abs(out.get((k[0], k[1], 'S' if k[2] == 'B' else 'B'), (-1,))[0] - q) < .5) for k, (q, v) in out.items()}


def compare_day(ours: pd.DataFrame, code: str, theirs: dict, say) -> Counter:
    n, left = Counter(), ours.copy()
    for (sym, client, side), (q, p, trip) in sorted(theirs.items()):
        x = left[left['side'].str[:1].eq(side) & (left['quantity'] - q).abs().lt(.5) & ((left['price'] - p).abs() <= max(.02, p * .002))]
        y = x[x[code].astype(str).eq(sym)]
        x = y if len(y) else x
        z = x[[who(str(c))[:6] == client[:6] for c in x['client_name']]]
        if len(x):
            n['right'] += 1
            if not len(z):
                n['right, client written another way'] += 1
            if not len(y):
                n['right, under another symbol'] += 1
            left = left.drop((z if len(z) else x).index[0])
        elif trip:
            n['bought and sold the same day, left out by rule'] += 1
        else:
            near = left[left[code].astype(str).eq(sym) & left['side'].str[:1].eq(side)]
            n['NOT WITH US'] += 1
            say(f'not with us: {sym} {side} {q:,.0f} at {p:,.2f}; ours that day: ' + ('; '.join(f'{a:,.0f} at {b:,.2f} ({f})' for a, b, f in zip(near['quantity'], near['price'], near['feeds'])) or 'none'))
    for r in left.to_dict('records'):
        n['ONLY WITH US'] += 1
        say(f"only with us: {r[code]} {r['side'][:1]} {r['quantity']:,.0f} at {r['price']:,.2f} ({r['feeds']}, {r['trades']} lines)")
    return n


def deals(r2, seed: int) -> int:
    from collectors.bse.client import BSEClient
    from nse_history_backfill import NSEClient
    d = _read(r2, 'clean/current/deals.parquet')
    d['day'] = pd.to_datetime(d['date']).dt.date
    days = sorted(random.Random(seed).sample(sorted(x for x in d['day'].unique() if x >= date(2025, 10, 8)), DAYS))
    print('days', [str(x) for x in days])
    nse, bse, total = NSEClient(), BSEClient(), defaultdict(Counter)
    for ex, code in (('nse', 'nse_symbol'), ('bse', 'bse_code')):
        for day in days:
            try:
                if ex == 'nse':
                    bulk, block = nse_rows(nse.deals('bulk_deals', day, day)), nse_rows(nse.deals('block_deals', day, day))
                else:
                    bulk, block = bse_rows(bse.deals('bulk', day, day)), bse_rows(bse.deals('block', day, day))
            except Exception as exc:  # noqa: BLE001
                print(ex, day, 'NOT READ', type(exc).__name__, str(exc)[:120])
                if any(c in str(exc) for c in ('401', '403', '429')):
                    break
                continue
            n = compare_day(d[d['day'].eq(day) & d['exchange'].eq(ex)], code, day_lines(bulk, block), lambda s: print('   ', ex, day, s))
            total[ex] += n
            print(ex, day, f'{len(bulk)} bulk and {len(block)} block lines:', dict(n))
    for ex, n in total.items():
        print('\n==', ex, dict(n))
    return 0


# --- funds ------------------------------------------------------------------------------------------------------------

ISIN = re.compile(r'^IN[E9][A-Z0-9]{9}$')
Q_HEAD = re.compile(r'quantity|qty|no\.?\s*of\s*(?:shares|units)|number of|\bunits\b', re.I)
V_HEAD = re.compile(r'(?:market|fair).{0,12}value|value|amount', re.I)


def books(body: bytes, name: str = ''):
    """(name, {sheet: rows}) of every workbook in a file."""
    if body[:2] == b'PK' and not any(n.startswith('xl/') for n in zipfile.ZipFile(io.BytesIO(body)).namelist()):
        z = zipfile.ZipFile(io.BytesIO(body))
        for n in z.namelist():
            if n.lower().endswith(('.xls', '.xlsx', '.xlsb', '.xlsm')):
                yield from books(z.read(n), n)
        return
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        yield name, pd.read_excel(io.BytesIO(body), sheet_name=None, header=None, dtype=object)


def sheet_lines(df: pd.DataFrame) -> list[tuple]:
    """(isin, quantity, value) of every line with an equity ISIN, by the column headings over it."""
    rows, out, col = df.values.tolist(), [], None
    for i, r in enumerate(rows):
        cells = [str(c).strip() if c is not None and c == c else '' for c in r]
        heads = [j for j, c in enumerate(cells) if 'isin' in c.lower() and len(c) < 40]
        if heads:
            under = [' '.join(str(rows[k][j]) for k in range(max(0, i - 1), min(len(rows), i + 2)) if j < len(rows[k]) and rows[k][j] == rows[k][j] and rows[k][j] is not None and _num(rows[k][j]) is None)
                     for j in range(len(cells))]
            own_q, own_v = [j for j, c in enumerate(cells) if Q_HEAD.search(c)], [j for j, c in enumerate(cells) if V_HEAD.search(c) and not re.search('%|percent', c, re.I)]
            q = own_q or [j for j, c in enumerate(under) if Q_HEAD.search(c)]
            v = own_v or [j for j, c in enumerate(under) if V_HEAD.search(c) and '%' not in c]
            col = (q[0] if q else None, v[0] if v else None)
            continue
        at = next((j for j, c in enumerate(cells) if ISIN.match(c.upper().replace(' ', ''))), None)
        if at is None or col is None or col[0] is None:
            continue
        isin = cells[at].upper().replace(' ', '')
        if isin[7:9] == '01' or isin.startswith('IN9'):
            out.append((isin, _num(r[col[0]]), _num(r[col[1]]) if col[1] is not None else None))
    return out


def funds(r2, seed: int) -> int:
    import clean_writer as cw
    import raw_coverage as rc
    from insiders_clean.mf_holdings import is_equity   # only to say which of our rows are shares
    ro, rng = rc.ReadOnly(r2, cw.BUCKET), random.Random(seed)
    have = sorted(k for k, _ in ro.list('archive/mf_schemes/')[0] if k.endswith('.parquet'))
    by = defaultdict(list)
    for k in have:
        by[k.rsplit('/', 1)[1][:-8]].append(k.split('month=')[1][:7])
    fetches = [k for k, _ in ro.list('raw_v2/amc/')[0] if '/fetches/' in k and k.endswith('.json')]
    print(len(by), 'houses,', len(have), 'house-months,', len(fetches), 'files fetched')
    with ThreadPoolExecutor(24) as pool:
        recs = [json.loads(b) | {'key': k} for k, b in zip(fetches, pool.map(ro.get, fetches)) if b]
    files = defaultdict(dict)
    for r in sorted(recs, key=lambda r: str(r.get('fetched_at_utc'))):
        m = (r.get('covers') or {}).get('month')
        if m and r.get('blob_key'):
            files[(r['dataset'].split('/')[0], m)][r['blob_key']] = r
    picks = [(h, m) for h, ms in sorted(by.items()) for m in rng.sample(ms, min(2, len(ms)))]
    total, house = Counter(), {}

    def one(pick):
        h, m = pick
        n, say, got, qs, bad = Counter(), [], defaultdict(float), defaultdict(list), []
        ours = ro.parquet(f'archive/mf_schemes/month={m}/{h}.parquet')
        seen = set()
        for r in files.get(pick, {}).values():
            try:
                body, why = rc._body(ro, r)
                for name, sheets in books(body, r.get('url') or ''):
                    for s, df in sheets.items():
                        lines = sheet_lines(df)
                        mark = tuple(lines)
                        if not lines or mark in seen:    # one sheet given twice (two versions, or the same file at two addresses)
                            n['sheets given twice'] += bool(lines)
                            continue
                        seen.add(mark)
                        for i, q, v in lines:
                            if q:
                                got[i] += q
                                qs[i].append((q, v))
            except Exception as exc:  # noqa: BLE001
                bad.append(f'{type(exc).__name__} {str(exc)[:60]}')
        if not got:
            return pick, Counter({'house-months not read by the checker': 1}), [f'{h} {m}: nothing read; {len(files.get(pick, {}))} files {Counter(bad).most_common(2)}']
        if bad:
            say.append(f'{h} {m}: {len(bad)} files not read by the checker: {Counter(bad).most_common(2)}')
        t = ours.groupby('isin').agg(shares=('shares', 'sum'), value=('value_lakh', 'sum'), name=('name', 'first'))
        ratios = [sum(v or 0 for _, v in qs[i]) / t.at[i, 'value'] for i in t.index if i in qs and t.at[i, 'value']]
        unit = pd.Series(ratios).median() if ratios else None
        n['unit ' + ('lakh' if unit and .99 < unit < 1.01 else 'rupees' if unit and 99000 < unit < 101000 else 'crore' if unit and .0099 < unit < .0101 else f'ODD {unit}')] += 1
        for i in sorted(set(t.index) | set(got)):
            a, b = t['shares'].get(i), got.get(i)
            if a is None or b is None or a != a:
                n['ONLY WITH US' if b is None else 'NOT WITH US'] += 1
                say.append(f"{h} {m} {i} {str(t['name'].get(i, ''))[:28]}: ours {a}, the file {b} in {len(qs.get(i, []))} lines {[q for q, _ in qs.get(i, [])][:4]}")
                continue
            v = sum(x or 0 for _, x in qs[i]) / (unit or 1)
            if abs(a - b) < 1.01 + 1e-6 * b and (not unit or abs(v - t.at[i, 'value']) <= max(.02, .002 * v) * len(qs[i])):
                n['right'] += 1
                n['scheme lines'] += len(qs[i])
            else:
                n['DIFFERS'] += 1
                say.append(f"{h} {m} {i} {t.at[i, 'name'][:28]}: ours {a:,.0f} worth {t.at[i, 'value']:,.1f} lakh in {int(ours['isin'].eq(i).sum())} schemes, the file {b:,.0f} worth {v:,.1f} in {len(qs[i])} lines; lines only there {sorted(Counter(q for q, _ in qs[i]) - Counter(ours.loc[ours['isin'].eq(i), 'shares']))[:4]}; only ours {sorted(Counter(ours.loc[ours['isin'].eq(i), 'shares']) - Counter(q for q, _ in qs[i]))[:4]}")
        return pick, n, say

    with ThreadPoolExecutor(6) as pool:
        for pick, n, say in pool.map(one, picks):
            total += n
            print(*pick, dict(n))
            for s in say[:6]:
                print('    ', s[:420])
            if len(say) > 6:
                print('     and', len(say) - 6, 'more')
    print('\n==', dict(total))
    return 0
