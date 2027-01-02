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
import time
import warnings
import zipfile
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from functools import lru_cache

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
        rows.append({'code': r['symbol'], 'who': r['clientname'], 'side': r['buysell'].upper()[:1], 'q': _num(r['quantitytraded']), 'p': _num(price), 'day': iso(r.get('date'))})
    return rows


def bse_rows(got: list[dict]) -> list[dict]:
    return [{'code': str(r['SCRIP_CODE']).strip(), 'who': str(r.get('CLIENT_NAME') or ''), 'side': {'P': 'B'}.get(str(r['TRANSACTION_TYPE']).strip().upper()[:1], str(r['TRANSACTION_TYPE']).strip().upper()[:1]),
             'q': _num(r['QUANTITY']), 'p': _num(r['PRICE']), 'day': iso(r.get('DEAL_DATE'))} for r in got]


def who(name: str) -> str:
    return re.sub(r'[^A-Z0-9]', '', name.upper())


def day_lines(rows: dict) -> dict:
    """{(company, client, side, exchange): (quantity, mean price)} by our written rule, worked out here on its own: bulk holds a client's whole
    day, block trades included, so the larger list stands; who bought and sold the same company on one day is netted over both exchanges, and
    left out when the two sides are within 1%. `rows`: {exchange: (bulk, block)}, each with `isin`."""
    day = {}
    for ex, lists in rows.items():
        for some in lists:
            d = defaultdict(lambda: [0.0, 0.0])
            for r in some:
                k = (r['isin'], who(r['who']), r['side'], ex)
                d[k][0] += r['q'] or 0
                d[k][1] += (r['q'] or 0) * (r['p'] or 0)
            for k, v in d.items():
                if k not in day or v[0] > day[k][0]:
                    day[k] = v
    side = defaultdict(float)
    for (i, c, s, _), (q, _) in day.items():
        side[i, c, s] += q
    out = {}
    for (i, c, s, ex), (q, v) in day.items():
        mine, other = side[i, c, s], side.get((i, c, 'S' if s == 'B' else 'B'), 0.0)
        kind = 'plain' if not other else 'day trade' if abs(mine - other) / max(mine, other) <= .01 else 'net' if mine > other else 'smaller side'
        out[i, c, s, ex] = (q * ((mine - other) / mine if kind == 'net' else 1), v / q if q else 0, kind, q)
    return out


def compare_day(ours: pd.DataFrame, theirs: dict, say) -> Counter:
    n, left = Counter(), ours.copy()
    for (i, client, side, ex), (q, p, kind, gross) in sorted(theirs.items()):
        x = left[left['exchange'].eq(ex) & left['side'].str[:1].eq(side) & left['key'].eq(i) & ((left['price'] - p).abs() <= max(.02, p * .002))]
        hit = x[(x['quantity'] - q).abs().lt(1)]
        if not len(hit) and kind != 'plain':
            hit = x[(x['quantity'] - gross).abs().lt(1)]     # a market maker keeps both sides, marked as one
            hit = hit[hit['client_is_market_maker'].astype(bool)]
        z = hit[[who(str(c))[:6] == client[:6] for c in hit['client_name']]]
        if len(hit):
            n['right'] += 1
            n['right: ' + kind] += 1
            n['client written another way'] += not len(z)
            left = left.drop((z if len(z) else hit).index[0])
        elif kind in ('day trade', 'smaller side'):
            n['bought and sold that day, left out by rule'] += 1
        else:
            near = ours[ours['key'].eq(i) & ours['side'].str[:1].eq(side)]
            n['NOT WITH US'] += 1
            say(f'not with us: {ex} {i} {side} {q:,.0f} at {p:,.2f} ({kind}); ours that day: ' + ('; '.join(f'{e} {a:,.0f} at {b:,.2f}' for a, b, e in zip(near['quantity'], near['price'], near['exchange'])) or 'none'))
    for r in left.to_dict('records'):
        n['ONLY WITH US'] += 1
        say(f"only with us: {r['exchange']} {r['key']} {r['side'][:1]} {r['quantity']:,.0f} at {r['price']:,.2f} ({r['feeds']}, {r['trades']} lines)")
    return n


def deals(r2, seed: int) -> int:
    from collectors.bse.client import BSEClient
    from nse_history_backfill import NseHistory
    d, key = ours_and_key(r2)
    days = sorted(random.Random(seed).sample(sorted(x for x in d['day'].unique() if x >= date(2025, 10, 8)), DAYS))
    nse, bse, total, got = NseHistory(), BSEClient(), Counter(), 0
    for day in days:
        rows = {'nse': tuple(nse_rows(again(lambda o=o: nse.deals(o, day, day))) for o in ('bulk_deals', 'block_deals')),
                'bse': (bse_rows(bse.deals('bulk', day, day)), bse_rows(bse.deals('block', day, day)))}
        for lists in rows.values():
            for some in lists:
                got += len(some)
                for r in some:
                    r['isin'] = key(r['code'])
        n = compare_day(d[d['day'].eq(day)], day_lines(rows), lambda s: print('   ', day, s))
        total += n
        print(day, {ex: (len(a), len(b)) for ex, (a, b) in rows.items()}, dict(n))
    print('\n==', got, 'lines of the exchanges on', len(days), 'days:', dict(total))
    return 1 if off(total) else 0


def ours_and_key(r2):
    d, sec = _read(r2, 'clean/current/deals.parquet'), _read(r2, 'clean/current/securities.parquet')
    d['day'] = pd.to_datetime(d['date']).dt.date
    plain = lambda s: re.sub(r'\.0$', '', str(s))    # noqa: E731
    isin = {**{s: i for s, i in zip(sec['nse_symbol'], sec['isin']) if isinstance(s, str)}, **{plain(b): i for b, i in zip(sec['bse_code'], sec['isin']) if b == b and b is not None}}
    was = {}                                         # a symbol of that day: what our own table calls the company it filed under it
    for s, i in zip(d['symbol'], d['isin']):
        if isinstance(i, str):
            was.setdefault(plain(s), i)
    key = lambda code: isin.get(code) or was.get(code) or code      # noqa: E731
    d['key'] = [i if isinstance(i, str) else plain(s) for i, s in zip(d['isin'], d['symbol'])]
    return d, key


def saved(r2, _seed: int = 0) -> int:
    """`BLIND_SAVED`: every deal day since 8 Oct 2025 against the exchanges' lists as last saved (the newest file that covers the day); asks no exchange."""
    import raw_reparse as rr
    d, key = ours_and_key(r2)
    lists, when = defaultdict(list), {}
    for ex, cat, name in (('nse', 0, 'bulk_deals'), ('nse', 1, 'block_deals'), ('bse', 0, 'bulk_deals_history'), ('bse', 1, 'block_deals_history')):
        newest = {}
        for rec, b in rr.bodies(r2, rr.records(r2, ex, name), {}):
            c = rec.get('covers') or {}
            if not (c.get('from') and c.get('to')) or (ex == 'nse' and b.lstrip()[:1] in (b'{', b'[')):
                continue
            by = defaultdict(list)
            for r in (nse_rows(b) if ex == 'nse' else bse_rows(rr.json_rows(b))):
                by[r['day']].append(dict(r, isin=key(r['code'])))
            for day in pd.date_range(c['from'], c['to']).strftime('%Y-%m-%d'):
                newest[day] = (by.get(day, []), rec['fetched_at_utc'])     # records come oldest first
        for day, (rows, at) in newest.items():
            lists[day, ex, cat] = rows
            when[ex, cat] = max(when.get((ex, cat), ''), at)
    print('newest file:', when)
    total, got, off_days = Counter(), 0, 0
    for day in sorted({k[0] for k in lists} | {str(x) for x in d['day'].unique()}):
        if day < '2025-10-08':
            continue
        rows = {ex: tuple(lists.get((day, ex, c), []) for c in (0, 1)) for ex in ('nse', 'bse')}
        got += sum(len(x) for v in rows.values() for x in v)
        n = compare_day(d[d['day'].astype(str).eq(day)], day_lines(rows), lambda t: print('   ', day, t[:230]))
        off_days += bool(n['NOT WITH US'] or n['ONLY WITH US'])
        total += n
    print('\n==', got, 'lines of the exchanges;', off_days, 'days with a difference:', dict(total))
    return 0


def repeats(r2, _seed: int = 0) -> int:
    """`BLIND_REPEATS`: how many times each deal line stands in the saved exchange files (the most in any one file that holds the day), in the
    archive, and in `deals` before its own rules add lines up. Lines the archive holds fewer times than a file are printed, without the client."""
    import raw_reparse as rr
    from clean_writer import read_archive
    from collectors.bse import parsers
    from insiders_clean import history
    for ex in ('bse', 'nse'):
        for cat in ('bulk_deals', 'block_deals'):
            best, stats, files = {}, {}, 0
            for name in ((f'{cat}_history',) if ex == 'bse' else (cat,)):
                for rec, b in rr.bodies(r2, rr.records(r2, ex, name), stats):
                    if ex == 'nse' and b.lstrip()[:1] in (b'{', b'['):
                        continue
                    n, files = Counter(), files + 1
                    for r in (parsers.deal_rows(rr.json_rows(b)) if ex == 'bse' else history.deal_rows(b)):
                        n[line_key(ex, cat, r)] += 1
                    for k, v in n.items():
                        if v > best.get(k, (0, ''))[0]:
                            best[k] = (v, rec.get('fetched_at_utc'))
            a = read_archive(r2, ex, cat)
            have = Counter(zip([iso(x) for x in a['canonical_event_date']], a['canonical_symbol'].astype(str).str.replace(r'\.0$', '', regex=True),
                               [who(str(c)) for c in a['canonical_client']], a['canonical_side'].astype(str).str[:1], [_num(x) for x in a['canonical_quantity']], [_num(x) for x in a['canonical_price']]))
            whole = {k[0] for k in best}
            print('   days with deals in the archive and no saved file: ' + ' '.join(sorted({k[0] for k in have} - whole)))
            short = {k: (v, have.get(k, 0)) for k, (v, _) in best.items() if v > have.get(k, 0)}
            print(f'== {ex} {cat}: {files} files {stats}; {sum(v for v, _ in best.values()):,} lines, {sum(v > 1 for v, _ in best.values())} kinds repeated; archive {len(a):,}; short {len(short)}')
            for k, (v, h) in sorted(short.items(), key=lambda x: x[0][:2])[-40:]:
                print('   ', k[0], k[1], k[3], f'{k[4]:,.0f} at {k[5]}: file {v}, archive {h}; the file was fetched', best[k][1])
            for k, (v, at) in sorted(best.items(), key=lambda x: x[0][:2]):
                if k[0] in ('2026-09-24', '2026-07-23', '2026-09-28') and v > 1:
                    print('   repeated', k[0], k[1], k[3], f'{k[4]:,.0f} at {k[5]}: file {v}, archive {have.get(k, 0)}', at)
    return 0


@lru_cache(None)
def iso(x) -> str:
    """2026-09-24 of a date in any form the exchanges write (day before month)."""
    x = str(x).strip()
    return x[:10] if re.match(r'\d{4}-', x) else pd.to_datetime(x, dayfirst=True).strftime('%Y-%m-%d')


def alike(r2, _seed: int = 0) -> int:
    """`BLIND_ALIKE`: lines one file holds for two names, alike in company, side, shares and price, that `deals` holds once. The names are not printed,
    only how the cleaner sees them (same client or not)."""
    from clean_writer import read_archive
    from insiders_clean.deals import add_entity_columns
    want = [('nse', '2025-10-31', 48000), ('bse', '2026-06-05', 2000000), ('nse', '2026-09-25', 160000), ('nse', '2026-09-28', 400000), ('bse', '2026-09-30', 250000), ('bse', '2026-07-23', 50000), ('bse', '2026-07-23', 30000), ('nse', '2026-10-07', 33200)]
    for ex in ('nse', 'bse'):
        a = pd.concat([read_archive(r2, ex, c).assign(feed=c[:5]) for c in ('bulk_deals', 'block_deals')], ignore_index=True)
        a['day'] = [iso(x) for x in a['canonical_event_date']]
        a['q'] = [_num(x) for x in a['canonical_quantity']]
        for e, day, q in want:
            x = a[a['day'].eq(day) & a['q'].eq(q)].copy()
            if e != ex or not len(x):
                continue
            x = add_entity_columns(x, 'canonical_client', prefix='client')
            x['name_no'] = pd.factorize([who(str(c)) for c in x['canonical_client']])[0]
            x['written'] = pd.factorize(x['canonical_client'])[0]
            x['client'] = pd.factorize(x['client_id'])[0]
            print('==', ex, day, q)
            print(x[[c for c in ('feed', 'canonical_symbol', 'canonical_side', 'canonical_price', 'written', 'name_no', 'client', 'source', 'first_seen', 'last_seen', 'kept', 'intraday_round_trip') if c in x]].to_string())
    return 0


def line_key(ex: str, cat: str, r: dict) -> tuple:
    import r2_writer
    c = r2_writer.canonicalize(ex, cat, r)
    return (iso(c['canonical_event_date']), re.sub(r'\.0$', '', str(c['canonical_symbol'])), who(str(c['canonical_client'])),
            str(c['canonical_side'])[:1], _num(c['canonical_quantity']), _num(c['canonical_price']))


def off(n: dict) -> bool:
    """More than one large deal in fifty missing or extra (1 Jan 2027: none), or nothing compared at all."""
    wrong = n.get('NOT WITH US', 0) + n.get('ONLY WITH US', 0)
    return not n.get('right') or wrong / (n['right'] + wrong) > .02


# --- funds ------------------------------------------------------------------------------------------------------------

ISIN = re.compile(r'^IN[E9][A-Z0-9]{9}$')
Q_HEAD = re.compile(r'quantity|qty|no\.?\s*of\s*(?:shares|units)|number of|\bunits\b', re.I)
V_HEAD = re.compile(r'(?:market|fair).{0,12}value|value|amount', re.I)


FUTURE = re.compile(r'\bfut(?:ure)?s?\b|\b(?:\d{1,2}[-/ ]?)?(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*[-/ ]?(?:20)?2[5-9]\b|\b2[5-9]/(?:0?[1-9]|1[0-2])/20\d\d', re.I)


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
    """(isin, quantity, value, a future?) of every line with an equity ISIN, by the column headings over it. A future is a line under a heading that
    names futures or derivatives, one named a future or by its expiry month, or one of fewer than no shares."""
    rows, out, col, under_futures = df.values.tolist(), [], None, False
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
        if at is None:
            words = ' '.join(c for c in cells if c and _num(c) is None)
            if words and len(words) < 200 and not re.match(r'(?:sub|grand|net)?[ -]?total', words, re.I):
                under_futures = bool(re.search(r'future|derivativ|option', words, re.I)) and not re.search(r'equity (?:&|and) equity related', words, re.I)
            continue
        if col is None or col[0] is None:
            continue
        isin = cells[at].upper().replace(' ', '')
        if isin[7:9] == '01' or isin.startswith('IN9'):
            q, said = _num(r[col[0]]), ' '.join(c for j, c in enumerate(cells) if j != at and _num(c) is None)
            future = under_futures or (q or 0) < 0 or bool(FUTURE.search(said))
            out.append((isin, q, _num(r[col[1]]) if col[1] is not None else None, future))
    return out


def again(f, tries: int = 3):
    for k in range(tries):
        try:
            return f()
        except Exception as exc:  # noqa: BLE001 -- a slow answer from our own store is asked for again; anything else is the caller's
            page = 'not CSV' in str(exc)     # NSE's web page in place of the file, for some minutes (2 Jan 2027, 03:30 IST): not a refusal
            if k == tries - 1 or not (page or 'imeout' in type(exc).__name__ + str(exc)):
                raise
            time.sleep(60 if page else 0)


def funds(r2, seed: int) -> int:
    import clean_writer as cw
    import raw_coverage as rc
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
    total = Counter()

    def one(pick):
        h, m = pick
        n, say, got, qs, bad = Counter(), [], defaultdict(float), defaultdict(list), []
        ours = ro.parquet(f'archive/mf_schemes/month={m}/{h}.parquet')
        seen = set()
        for r in files.get(pick, {}).values():
            try:
                body = again(lambda: rc._body(ro, r)[0])   # noqa: B023
                for name, sheets in books(body, r.get('url') or ''):
                    for s, df in sheets.items():
                        lines = sheet_lines(df)
                        mark = tuple(lines)
                        if not lines or mark in seen:    # one sheet given twice (two versions, or the same file at two addresses)
                            n['sheets given twice'] += bool(lines)
                            continue
                        seen.add(mark)
                        for i, q, v, future in lines:
                            if q and i.startswith('IN9'):      # partly paid: kept in the line archive and added when the tables are built
                                n['partly paid lines'] += 1
                            elif q and future:
                                n['futures, not shares'] += 1
                            elif q:
                                got[i] += q
                                qs[i].append((q, v))
            except Exception as exc:  # noqa: BLE001
                bad.append(f'{type(exc).__name__} {str(exc)[:60]}')
        if not got:
            covers = Counter(str((r.get('covers') or {}))[:60] + ' ' + str(r.get('kind') or r.get('url') or '')[-40:] for r in recs if r['key'].split('raw_v2/amc/')[1].startswith(h)).most_common(3)
            return pick, Counter({'house-months not read by the checker': 1}), [f'{h} {m}: nothing read; its records {covers}; {len(files.get(pick, {}))} files {Counter(bad).most_common(2)}']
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
                say.append(f"{h} {m} {i} {str(t.at[i, 'name'])[:28]}: ours {a:,.0f} worth {t.at[i, 'value']:,.1f} lakh in {int(ours['isin'].eq(i).sum())} schemes, the file {b:,.0f} worth {v:,.1f} in {len(qs[i])} lines; lines only there {sorted(Counter(q for q, _ in qs[i]) - Counter(ours.loc[ours['isin'].eq(i), 'shares']))[:4]}; only ours {sorted(Counter(ours.loc[ours['isin'].eq(i), 'shares']) - Counter(q for q, _ in qs[i]))[:4]}")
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


def partly(r2, _seed: int) -> int:
    """Partly paid shares (IN9...) the houses filed, by company and month, beside the same company's ordinary shares in the house archive."""
    import mf_portfolios as mp
    from insiders_clean import mf_holdings as mh
    x, read = mp.partly_paid(r2, keep=False)
    hs = mp._concat(r2, mp.ARCHIVE)
    x['in_arbitrage'] = x['shares'].where(mh.is_arbitrage(x['scheme']), 0)
    g = x.groupby(['issuer', 'month']).agg(houses=('amc', 'nunique'), schemes=('scheme_key', 'size'), shares=('shares', 'sum'), in_arbitrage=('in_arbitrage', 'sum'), crore=('value_lakh', lambda v: v.sum() / 100)).reset_index()
    o = hs.assign(issuer=hs['isin'].str[3:7]).groupby(['issuer', 'month']).agg(name=('name', 'first'), ordinary=('shares', 'sum'), ord_crore=('value_lakh', lambda v: v.sum() / 100)).reset_index()
    print(len(read), 'house-months of lines,', len(set(zip(hs['amc'], hs['month']))), 'archived')
    print(g.merge(o, on=['issuer', 'month'], how='left').assign(name=lambda d: d['name'].astype(str).str[:26]).round(1).to_string(index=False))
    h, _, rep = mh.add_partly_paid(hs, mp._concat(r2, mp.SCHEME_ARCHIVE), x, read)
    print(len(hs), '->', len(h), 'house rows;', {k: v for k, v in rep.items() if k != 'added'}, 'shares added', round(h['shares'].sum() - hs['shares'].sum()))
    return 0


# --- offers -----------------------------------------------------------------------------------------------------------

OFFER_WORDS = {'buyback': r'buy[\s-]*back', 'qip': r'\bqip\b|qualified institution', 'takeover': r'open offer|detailed public statement|letter of offer.{0,60}takeover|\bSAST\b.{0,40}offer',
               'rights': r'rights issue|rights entitlement|issue of .{0,40}rights basis', 'delisting': r'(?:voluntary )?delisting offer|delisting of (?:the )?equity'}
TELLS = re.compile(r'(?:rs\.?|inr|₹|rupees)\s*[\d,]+|record date|floor price|offer price|issue price|not exceeding|up\s*to [\d,]{5,}|maximum|tender|stock exchange mechanism|open market|clos(?:e|ing|ure)', re.I)
HIDE = [(re.compile(r'\b[A-Z]{5}\d{4}[A-Z]\b'), '<pan>'), (re.compile(r'\S+@\S+'), '<mail>'), (re.compile(r'(?:\+91|\b0\d{2,4})[\s-]?\d[\d\s-]{6,}'), '<phone>'),
        (re.compile(r'\b(?:mr|mrs|ms|dr|shri|smt)\.?\s+[A-Z][\w.]*(?:\s+[A-Z][\w.]*){0,3}', re.I), '<name>'), (re.compile(r'\bDIN\b[\s:.-]*\d+', re.I), '<din>')]


PLAIN = re.compile(r'\b(?!(?:The|Buyback|Buy|Equity|Shares?|Board|Record|Date|Maximum|Minimum|Price|Size|Offer|Floor|Issue|Rs|INR|Rupees|Regulations?|Company|January|February|March|April|May|June|July|August|September|October|November|December|Crores?|Lakhs?)\b)[A-Z][A-Za-z.]*(?:\s+[A-Z][A-Za-z.]*)+')


def tells(text: str, n: int = 9) -> list[str]:
    """The sentences of a filing that hold its terms, without people, phone or tax numbers."""
    t, out = re.sub(r'\s+', ' ', text), []
    for rx, w in HIDE:   # before the text is cut at full stops: "Mr." ends with one
        t = rx.sub(w, t)
    t = PLAIN.sub('~', t)     # a run of capitalised words can be a person's name (signatures): never printed
    for s in re.split(r'(?<=[a-z\)])\.\s+(?=[A-Z])|;\s', t):
        if len(TELLS.findall(s)) >= 2 and re.search(r'\d', s):
            out.append((len(set(x.lower()[:6] for x in TELLS.findall(s))), s.strip()[:330]))
    keep = sorted(range(len(out)), key=lambda i: -out[i][0])[:n]
    return [out[i][1] for i in sorted(keep)]


def offers(r2, seed: int) -> int:
    """For a reader: the terms as each filing gives them, first; our answers after all of them; then every company whose announcements of
    90 days speak of an offer no table of ours has."""
    import time

    import pymupdf
    from announcement_sample import download
    co = _read(r2, 'clean/current/coming_offers.parquet')
    co['d'] = pd.to_datetime(co['announced_on'])
    part = {1: co[~co['state'].isin(['over', 'dropped'])], 2: co[co['state'].isin(['over', 'dropped'])].iloc[:30], 3: co[co['state'].isin(['over', 'dropped'])].iloc[30:]}.get(seed)
    if part is not None:
        for r in part.to_dict('records'):
            print(f"\n## {r['symbol']} {r['kind']} filed {str(r['filed_on'])[:10]}")
            try:
                pdf = pymupdf.open(stream=download(r['file_url']), filetype='pdf')
                text = ' '.join(pg.get_text() for pg in pdf)
                print(f'{len(pdf)} pages, {len(text)} letters')
                for s in tells(text):
                    print('  -', s)
            except Exception as exc:  # noqa: BLE001
                print('  not read:', type(exc).__name__, str(exc)[:80])
            time.sleep(1.5)
        print('\n\n===== OURS')
        pd.set_option('display.width', 260); pd.set_option('display.max_rows', 200); pd.set_option('display.max_columns', 30)
        print(part[['symbol', 'kind', 'state', 'route', 'announced_on', 'price', 'max_price', 'shares', 'amount', 'record_date', 'last_day_to_buy', 'floor_price', 'issue_price', 'ended_on']].to_string(index=False))
        return 0
    # seed 9: NSE's own list of tenders now, and the announcements of offers no table has
    from collectors.nse_events.client import NSEClient
    nse, t = NSEClient(), _read(r2, 'clean/current/tenders.parquet')
    for what, rows in (('active', nse.tender_offers_active()), ('past', nse.tender_offers_past())):
        print(what, len(rows), 'on NSE; the first as sent:', {k: str(v)[:40] for k, v in (rows[0] if rows else {}).items() if not isinstance(v, (list, dict))})
        n = Counter()
        for r in rows:
            vals = [str(v) for v in r.values()]
            x = t[t['symbol'].astype(str).str.upper().eq(str(r.get('symbol')).strip().upper())]
            want = {'price': _num(re.sub(r'(?i)rs\.?', '', str(r.get('band') or r.get('floorPrice') or ''))), 'size': _num(r.get('issueSize')), 'tendered': _num(r.get('totQty'))}
            days = {pd.to_datetime(v, errors='coerce', dayfirst=True) for v in vals if re.match(r'^\d{1,2}-[A-Za-z]{3}-\d{4}', v)}
            hit = [q for q in x.to_dict('records') if pd.Timestamp(q['offer_close']).normalize() in {d.normalize() for d in days if d == d}] if len(x) and len(days) else []
            bad = [k for k, c in (('price', 'offer_price'), ('size', 'shares_sought'), ('tendered', 'shares_tendered')) if hit and want[k] is not None and _num(hit[0].get(c)) is not None and abs(_num(hit[0][c]) - want[k]) > .01]
            n['not with us' if not hit else 'differs' if bad else 'right'] += 1
            if not hit or bad:
                recent = any(d >= pd.Timestamp(2025, 10, 1) for d in days if d == d)
                n['of them since Oct 2025'] += recent
                if recent:
                    print('   ', r.get('symbol'), sorted(str(d)[:10] for d in days if d == d), want, 'ours:', [(str(q['offer_close'])[:10], q.get('offer_price'), q.get('shares_sought'), q.get('shares_tendered')) for q in x.to_dict('records')][:3], bad)
        print('   ', dict(n))
    sec = _read(r2, 'clean/current/securities.parquet')
    code = {re.sub(r'\.0$', '', str(b)): s for b, s in zip(sec['bse_code'], sec['nse_symbol']) if b == b and isinstance(s, str)}
    cols = {'buyback': {'coming_offers', 'buybacks', 'tenders'}, 'qip': {'coming_offers', 'qip'}, 'takeover': {'tenders'}, 'rights': {'rights'}, 'delisting': {'tenders'}}
    have = {k: {str(s).upper() for name in v for s in _read(r2, f'clean/current/{name}.parquet')['symbol']} for k, v in cols.items()}
    said = defaultdict(list)
    for m in ('2026-10', '2026-11', '2026-12'):
        for ex in ('nse', 'bse'):
            a = _read(r2, f'archive/announcements/{ex}/year={m[:4]}/month={m[5:]}.parquet')
            sym = a['symbol'] if ex == 'nse' else a['bse_code'].astype(str).map(lambda b: code.get(b, b))
            text = a['subject'].fillna('').astype(str) + ' ' + a[[c for c in ('text', 'headline') if c in a][0]].fillna('').astype(str)
            for kind, rx in OFFER_WORDS.items():
                for i in a.index[text.str.contains(rx, case=False, regex=True)]:
                    said[(kind, str(sym[i]).upper())].append((str(a.at[i, 'broadcast_at'])[:10], ex, text[i]))
    for kind in OFFER_WORDS:
        who_ = [s for k, s in said if k == kind]
        miss = [s for s in who_ if s not in have[kind]]
        print(f'\n== {kind}: {len(who_)} companies speak of one in Oct-Dec 2026, {len(who_) - len(miss)} in our tables, {len(miss)} not')
        for s in sorted(miss, key=lambda s: -len(said[(kind, s)]))[:70]:
            x = said[(kind, s)]
            one = re.sub(r'\s+', ' ', x[-1][2])
            for rx, w in HIDE:
                one = rx.sub(w, one)
            print(f'   {s} {len(x)}x last {x[-1][0]} {x[-1][1]}: {one[:170]}')
    return 0
