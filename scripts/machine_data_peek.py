"""How much of what the same-day reader reads from documents the exchanges also give as data, how soon, and whether the two agree
(read only, 31 Dec 2026). MACHINE_DATA in Clean peek. Companies, days and figures only: the log is public.

For each stake or pledge filing of the reader's window: the first machine-readable row with the same company, shares and side within
four days of the trade, in each source, and the hours from the document to that row."""
from __future__ import annotations

import json

import pandas as pd

from clean_writer import read_parquet

num = lambda s: pd.to_numeric(s, errors='coerce')   # noqa: E731
day = lambda s: pd.to_datetime(s, errors='coerce', format='mixed', utc=False)   # noqa: E731


def naive(s) -> pd.Series:
    x = pd.to_datetime(s.astype(str), errors='coerce', format='mixed', utc=True)
    has_zone = s.astype(str).str.contains(r'\+05:?30')
    return x.dt.tz_convert('Asia/Kolkata').dt.tz_localize(None).where(has_zone, x.dt.tz_localize(None))


def run(r2) -> None:
    get = lambda t: read_parquet(r2, f'clean/current/{t}.parquet')   # noqa: E731
    reads = read_parquet(r2, 'archive/same_day/reads.parquet')
    dep, sast, bsast, ins, enc, benc, reg31 = (get(t) for t in ('depository_trades', 'sast', 'bse_sast', 'insider_trades', 'encumbrances', 'bse_encumbrances', 'bse_reg31'))
    for n, t in (('depository_trades', dep), ('sast', sast), ('bse_sast', bsast), ('insider_trades', ins), ('encumbrances', enc), ('bse_encumbrances', benc), ('bse_reg31', reg31)):
        print(n, len(t), list(t.columns))
    d = dep.assign(td=day(dep['trade_date']), mp=day(dep['made_public']), q=num(dep['shares']))
    r = d[d['td'].ge('2026-10-01')]
    lag = (r['mp'].dt.normalize() - r['td']).dt.days
    print('\ndepository: days from trade to public', lag.describe(percentiles=[.1, .25, .5, .75, .9, .99]).to_dict())
    print(r.groupby('is_promoter').apply(lambda g: (g['mp'].dt.normalize() - g['td']).dt.days.describe(percentiles=[.5, .75, .9]).to_dict()).to_dict())
    print('latest trade', d['td'].max(), 'latest public', d['mp'].max(), '\nroutes', d['route'].value_counts().to_dict())
    print(d[d['mp'].ge('2026-12-20')].groupby([d['mp'].dt.date, d['td'].dt.date]).size().unstack(0, fill_value=0).to_string())

    def rows(t, q, when, public, side, isin='isin', symbol='symbol'):
        return pd.DataFrame({'isin': t[isin].astype(str).str[:9] if isin in t else '', 'sym': t[symbol].astype(str) if symbol in t else '', 'q': num(t[q]), 'when': naive(t[when]).dt.normalize(),
                             'pub': naive(t[public]) if public in t else pd.NaT, 'side': side(t)})
    ab = lambda c: lambda t: t[c].astype(str).str.lower().map(lambda x: 'b' if x.startswith(('acq', 'buy')) else 's' if x.startswith(('sal', 'sel', 'dis')) else '')   # noqa: E731
    src = {'depository': rows(d, 'shares', 'trade_date', 'made_public', ab('side')), 'nse_list': rows(sast, 'shares_traded', 'trade_date_to', 'broadcast_ts', ab('action_type')),
           'bse_list': rows(bsast[bsast['source'].ne('depository')] if 'source' in bsast else bsast, 'shares_traded', 'trade_date_to', 'broadcast_ts', ab('action_type'))}
    qi = next(c for c in ('shares', 'quantity', 'shares_traded', 'securities') if c in ins)
    ti = next(c for c in ('trade_date_to', 'transaction_date', 'trade_date') if c in ins)
    pi = next((c for c in ('broadcast_ts', 'broadcast_date', 'filed_on') if c in ins), '')
    si = next(c for c in ('side', 'action_type', 'transaction_type') if c in ins)
    src['insider_list'] = rows(ins, qi, ti, pi, ab(si))
    ev = lambda t: t['event_type'].astype(str).str.lower().str[:3]   # noqa: E731
    pl = {'nse_pledges': rows(enc, 'shares', 'event_from', 'broadcast_date', ev), 'bse_pledges': rows(benc, 'shares', 'event_from', 'broadcast_date', ev)}
    out = []
    for f in reads.to_dict('records'):
        if f['status'] != 'ok':
            out.append({'symbol': f['symbol'], 'isin': str(f['isin'])[:9], 'ex': f['exchange'], 'about': f['about'], 'at': str(f['broadcast_at'])[:16], 'status': f['reason']})
            continue
        got = json.loads(f['rows'])
        for kind, use, qq, ww, ss in (('stakes', src, 'shares_traded', 'trade_date_to', lambda x: 'b' if x['action_type'] == 'Acquisition' else 's'), ('pledges', pl, 'shares', 'event_from', lambda x: x['event_type'].lower()[:3])):
            for x in got[kind]:
                o = {'symbol': f['symbol'], 'isin': str(f['isin'])[:9], 'ex': f['exchange'], 'about': kind, 'at': str(f['broadcast_at'])[:16], 'status': 'ok', 'q': float(x[qq]), 'when': str(x[ww])[:10], 'side': ss(x), 'mode': x.get('mode')}
                w = pd.Timestamp(o['when'])
                for n, t in use.items():
                    here = t[(t['isin'].eq(o['isin']) | t['sym'].eq(o['symbol'])) & (t['when'] - w).abs().le(pd.Timedelta(days=4))]
                    m = here[here['q'].eq(o['q']) & here['side'].eq(o['side'])].sort_values('pub')
                    o[n] = 'yes' if len(m) else ('other' if len(here) else '')
                    o[n + '_h'] = round((m['pub'].iloc[0] - pd.Timestamp(o['at'])).total_seconds() / 3600) if len(m) and pd.notna(m['pub'].iloc[0]) else None
                    o[n + '_day'] = str(m['when'].iloc[0])[:10] if len(m) else None
                out.append(o)
    o = pd.DataFrame(out)
    ok = o[o['status'].eq('ok')]
    for kind, use in (('stakes', src), ('pledges', pl)):
        k = ok[ok['about'].eq(kind)]
        print(f'\n== {kind} read: {len(k)}')
        for n in use:
            print(n, k[n].replace('', 'nothing').value_counts().to_dict(), 'hours after the document', num(k[n + '_h']).describe().round(0).to_dict(), 'day differs', int((k[n + '_day'].notna() & k[n + '_day'].ne(k['when'])).sum()))
        anyy = k[[*use]].eq('yes').any(axis=1)
        print('found as data in any:', int(anyy.sum()), 'by age of filing:', k.assign(a=anyy, d=k['at'].str[:10]).groupby('d')['a'].agg(['sum', 'count']).to_dict('index'))
        print(k[[c for c in k if not c.endswith('_h') and c not in ('status', 'isin')]].to_string(index=False, max_rows=None))
    bad = o[o['status'].ne('ok')]
    print('\n== not read, and what data there is for the company from ten days before the document')
    for b in bad.to_dict('records'):
        t0 = pd.Timestamp(b['at']).normalize()
        use = pl if b['about'] == 'pledge' else src
        has = {n: int((((t['isin'] == b['isin']) | (t['sym'] == b['symbol'])) & t['when'].between(t0 - pd.Timedelta(days=10), t0)).sum()) for n, t in use.items()}
        print(b['symbol'], b['ex'], b['about'], b['at'], '|', b['status'], '|', has)
