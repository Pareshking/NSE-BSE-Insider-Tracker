"""Random rows of the site's tables against the original filing, downloaded afresh from the exchange and read by code that shares nothing with the
collectors (audit, 1 Jan 2027). `BLIND:SEED` in Clean peek. Writes nothing; companies, dates and figures only, never a person's name.

Each filing is an XML of facts. A row is right when one context of the filing holds its figures together; a figure found only elsewhere in the
filing, or nowhere, is printed."""
from __future__ import annotations

import io
import time
import xml.etree.ElementTree as ET
from collections import defaultdict

import pandas as pd

WRONG_SHARE = .2     # more than one in five of a table's rows off turns the run red (1 Jan 2027: 1 of 29 results, 0 of 15 shareholdings, 2 of 12 share issues)
TAKE = {'insider_trades': 40, 'results': 30, 'shareholding': 15, 'preferential': 15}



def num(x):
    try:
        v = float(str(x).replace(',', '').strip())
    except ValueError:
        return None
    return None if v != v else v


def facts(data) -> dict:
    """{context: {tag: text}}; a tag given twice in a context keeps both, joined by a bar."""
    out: dict = defaultdict(dict)
    for e in ET.fromstring(data.encode() if isinstance(data, str) else data).iter():
        c, t = e.attrib.get('contextRef'), (e.text or '').strip()
        if c and t:
            k = e.tag.split('}')[-1]
            out[c][k] = t if k not in out[c] else out[c][k] + '|' + t
    return out


def same(a, b) -> bool:
    return a is not None and b is not None and abs(a - b) <= max(.006, abs(b) * .0005)


def holds(ctx: dict, v) -> list:
    return [k for k, t in ctx.items() if any(same(num(x), v) for x in t.split('|'))]


def scaled(f: dict, v) -> list:
    """A result filed in lakhs, millions or crores (Flair, Sept 2026); only where the filing says so."""
    by = {'lakh': 1e5, 'million': 1e6, 'crore': 1e7}
    said = ' '.join(t for x in f.values() for k, t in x.items() if 'ound' in k).lower()
    return [(c, t) for w, d in by.items() if w in said for c, x in f.items() for t in holds(x, v / d)]


def summed(f: dict, v) -> list:
    """A figure the filing gives buyer by buyer: one tag's numbers together (D B Realty, Dec 2025)."""
    tot: dict = defaultdict(float)
    for x in f.values():
        for k, t in x.items():
            tot[k] += sum(num(q) or 0 for q in t.split('|'))
    return [('sum', k) for k, t in tot.items() if same(t, v)]


def day_in(ctx: dict, v) -> bool:
    d = pd.to_datetime(v, errors='coerce')
    return pd.isna(d) or any(pd.to_datetime(x, errors='coerce', dayfirst='-' in x and x.index('-') < 4) == d.normalize() for k, t in ctx.items() if 'ate' in k for x in t.split('|'))


def judge(table: str, r: dict, f: dict) -> tuple[str, str]:
    if table == 'insider_trades':
        want = {k: num(r.get(k)) for k in ('quantity', 'value_filed', 'holding_before', 'holding_after')}
        want = {k: v for k, v in want.items() if v is not None}
        best = max(f.values(), key=lambda c: sum(bool(holds(c, v)) for v in want.values()) + .5 * day_in(c, r['trade_date_to']), default={})
        bad = [k for k, v in want.items() if not holds(best, v)]
        if not day_in(best, r['trade_date_to']):
            bad.append('trade_date_to')
        side = ' '.join(t for k, t in best.items() if 'ransaction' in k and ('ype' in k or 'ode' in k)).lower()
        if r['side'] == 'BUY' and not any(x in side for x in ('buy', 'acqui', 'purch', 'allot', 'esop', 'creat', 'inter', 'gift', 'transmi', 'rights', 'pref')) or r['side'] == 'SELL' and not any(
                x in side for x in ('sell', 'sale', 'dispos', 'revo', 'invo', 'inter', 'gift', 'transmi', 'buy')):
            bad.append(f'side ({side[:60]})')
        return ('right', '') if not bad else ('differs', '; '.join(f'{k} {r.get(k, "")}' for k in bad) + ' | filed: ' + '; '.join(
            f'{k}={t[:24]}' for k, t in best.items() if not any(x in k for x in ('Name', 'Address', 'PAN', 'Pan', 'Person', 'Contact', 'Designation', 'DIN', 'Identification')))[:600])
    names = {'results': ('quarter_revenue', 'quarter_profit'), 'shareholding': ('promoter_holding_pct', 'total_shares'), 'preferential': ('shares_allotted', 'offer_price', 'securities_proposed', 'icdr_min_price')}[table]
    bad, good = [], []
    for k in names:
        v = num(r.get(k))
        if v is None or (k == 'securities_proposed' and r.get('stage') == 'listing'):     # the size asked for is in the earlier filing, not in the one of the listing (Religare)
            continue
        at = [(c, t) for c, x in f.items() for t in holds(x, v)] or ([(c, t) for c, x in f.items() for t in holds(x, v / 100)] if k.endswith('pct') else scaled(f, v) if table == 'results' else summed(f, v) if k == 'securities_proposed' else [])
        (good if at else bad).append(f'{k} {v:g}' + (f' as {at[0][1]} [{at[0][0][:14]}]' if at else ''))
    return ('differs', '; '.join(bad) + ' | found ' + '; '.join(good)) if bad else ('right', '; '.join(good))


def run(r2, seed: int = 1) -> int:
    import clean_writer as cw
    from collectors.nse_events.client import NSEClient
    nse, red = NSEClient(), []
    for t, n in TAKE.items():
        d = pd.read_parquet(io.BytesIO(r2.get_object(Bucket=cw.BUCKET, Key=f'clean/current/{t}.parquet')['Body'].read()))
        u = next((c for c in ('source_url', 'xbrl_url') if c in d), None)
        if not u:
            print(t, 'no address of the filing', list(d.columns)); continue
        x = d[d[u].astype('string').str.contains(r'\.xml', na=False)]
        if t == 'insider_trades':
            x = x[x['is_primary'].astype(bool)]
        if t == 'results' and 'period_end' in x:
            x = x[pd.to_datetime(x['period_end'], errors='coerce') >= '2026-06-30']
        print(f'\n== {t}: {len(d)} rows, {len(x)} with a filing to read; {n} taken')
        res = defaultdict(int)
        for r in x.sample(min(2 * n, len(x)), random_state=seed).to_dict('records'):     # a filing NSE no longer serves is replaced by the next one drawn
            if res['right'] + res['differs'] >= n:
                break
            try:
                ans, why = judge(t, r, facts(nse.xbrl(r[u])))
            except Exception as exc:  # noqa: BLE001
                ans, why = 'not read', f'{type(exc).__name__} {str(exc)[:160]}'
                if any(c in str(exc) for c in ('401', '403', '429')):
                    print('stopped:', exc); return 1
            res[ans] += 1
            print(ans, '|', r.get('symbol'), '|', r.get('kind') or r.get('stage') or '', '|', str(r.get('trade_date_to') or r.get('period_end') or r.get('quarter_end') or r.get('posted_on'))[:10], '|', why)
            time.sleep(.6)
        print(t, dict(res))
        red += [t] if too_many(res) else []
    print('over one in five differ: ' + ', '.join(red) if red else 'no table is over one in five')
    return 1 if red else 0


def too_many(res: dict) -> bool:
    """Judged rows only; a table none of whose filings could be read says nothing and is red too."""
    n = res.get('right', 0) + res.get('differs', 0)
    return not n or res.get('differs', 0) / n > WRONG_SHARE
