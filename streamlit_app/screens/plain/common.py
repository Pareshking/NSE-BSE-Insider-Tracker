"""What the plain pages share: loading, company sizes and sectors for the filters, the dates ahead."""
from __future__ import annotations

import re

import pandas as pd
import streamlit as st
from data import store
from screens import facts
from screens.ctx import load, looking_from, need_data
from ui import plain as p

from insiders_clean import bse_events, week
from insiders_clean import plain_words as w

num = week.num
AHEAD = 30


OLD_PRICE_DAYS = 8


def ready():
    ctx = load()
    return ctx if need_data(ctx) and ctx.ref is not None else None


def key(ctx) -> str:
    return f'{ctx.ref} {looking_from(ctx):%Y-%m-%d}'   # the pages that look ahead change with the day, not only with the data


@st.cache_data(ttl=3600, show_spinner=False, max_entries=2)
def _meta(_ctx, ref_key: str) -> dict:
    from screens import dashboard
    px, sec = facts.shared(_ctx)['px'], dashboard.sector_map(store.industry_table(), _ctx.securities)[0]
    return {i: (v.get('mcap_bucket') if isinstance(v.get('mcap_bucket'), str) else '', sec.get(i) or '') for i, v in px.items()} | \
        {i: ('', s) for i, s in sec.items() if i not in px and isinstance(s, str)}


def meta(ctx) -> dict:
    """isin -> (size, sector)."""
    return _meta(ctx, key(ctx))


def name(ctx, isin, alt=None) -> str:
    n = facts.shared(ctx)['names'].get(isin)
    return p.esc(n if isinstance(n, str) and n else w.person(alt) if isinstance(alt, str) and alt else isin)


def href(ctx, isin, sym=None) -> str:
    s = facts.shared(ctx)['syms'].get(isin)
    return p.co(s or (sym if isinstance(sym, str) else None))


def close(ctx, isin):
    return num((facts.shared(ctx)['px'].get(isin) or {}).get('latest_close'))


def old_price(ctx, isin) -> str:
    """', last traded 3 Nov' where the price is from more than a week before our last day: a suspended share has no price now."""
    d = pd.to_datetime((facts.shared(ctx)['px'].get(isin) or {}).get('last_date'), errors='coerce')
    return f', last traded {w.day(d)}' if pd.notna(d) and (pd.Timestamp(ctx.ref) - d).days > OLD_PRICE_DAYS else ''


def mcap(ctx, isin):
    return num((facts.shared(ctx)['px'].get(isin) or {}).get('market_cap'))


def who_line(people, group: bool = False) -> str:
    """'Vinod Holdings and 2 others'."""
    names = [w.person(x, 34) for x in (people if isinstance(people, (list, tuple)) else []) if str(x).strip()]
    if not names:
        return 'Owners’ family and companies' if group else ''
    return p.esc(names[0]) + ('' if len(names) == 1 else f' and {p.esc(names[1])}' if len(names) == 2 else f' and {len(names) - 1} others')


@st.cache_data(ttl=3600, show_spinner=False, max_entries=2)
def ahead(_ctx, ref_key: str) -> pd.DataFrame:
    """The next AHEAD days, in date order: kind (lock, meet, results, offer, other), date, isin, sym, name, what, pct (of the company)."""
    from screens import filings_all as fa
    ctx, ref = _ctx, looking_from(_ctx)
    d = facts.shared(ctx)
    end, rows = ref + pd.Timedelta(days=AHEAD), []
    mine = facts.owners_locks(ctx)
    lk = d['lock']
    if not lk.empty:
        x = lk.assign(_d=pd.to_datetime(lk['expires']).dt.normalize(), _s=pd.to_numeric(lk['shares_now'] if 'shares_now' in lk else lk['shares'], errors='coerce'))
        x = x[x['_d'].ge(ref) & x['_d'].le(end)]   # from today: after a weekend the last filing day is behind
        for (i, day), g in x.groupby(['isin', '_d']):
            tot, s = num((d['hold'].get(i) or {}).get('total_shares')), g['_s'].sum(min_count=1)
            v = pd.to_numeric(g['at_market'], errors='coerce').sum(min_count=1) if 'at_market' in g else None
            pct = facts.lock_pct(s, v, tot, mcap(ctx, i))
            whom = ' and '.join(dict.fromkeys(str(q) for q in g['what'].dropna())) if 'what' in g else ''
            rows.append({'kind': 'lock', 'owners': facts.owners_lock(g, mine), 'date': day, 'isin': i, 'sym': d['syms'].get(i) or g['symbol'].iloc[0], 'pct': pct, 'value': v,
                         'what': 'Locked shares can be sold' + ('' if pct else f': {w.rupees(v)}, share of the company not known' if num(v) else ', how many is not filed'), 'more': whom})
    u, _ = fa._upcoming(ctx, ref, fa._names(ctx))
    if not u.empty:
        for r in u[u['kind'] != 'lockin'].to_dict('records'):
            i = r.get('isin') if isinstance(r.get('isin'), str) else d['isin_of'].get(str(r.get('symbol')).upper())
            said = str(r['what']).replace('Board meets: ', 'Board considers ').replace('fund raising', 'raising money').replace('Buyback tender closes', 'Last day of the buyback offer')
            rows.append({'kind': 'meet' if r['kind'] == 'meeting' else 'offer', 'date': r['date'], 'isin': i, 'sym': r.get('symbol'), 'what': said, 'more': str(r.get('detail') or ''), 'alt': r.get('company')})
    t, shown = store.table('tenders'), {(r['isin'], r['date']) for r in rows if r['kind'] == 'offer'}   # takeovers and delistings are open offers too (audit, 1 Jan 2027)
    if len(t) and {'isin', 'offer_type', 'offer_close', 'status'} <= set(t):
        shut = pd.to_datetime(t['offer_close'], errors='coerce').dt.normalize()
        for r in t[t['status'].eq('active') & (shut >= ref) & (shut <= end)].assign(_c=shut).to_dict('records'):
            if (r['isin'], r['_c']) not in shown and not (r['offer_type'] == 'buyback' and any(i == r['isin'] for i, _ in shown)):
                rows.append({'kind': 'offer', 'date': r['_c'], 'isin': r['isin'], 'sym': r.get('symbol'), 'more': '', 'alt': r.get('company'), 'what': {
                    'buyback': 'Last day of the buyback offer', 'delisting': 'Last day of the offer to leave the exchange'}.get(r['offer_type'], 'Last day of the takeover offer')})
    t = store.table('takeover_offers')   # the fixed dates only: planned ones move
    if len(t) and {'isin', 'opens', 'closes', 'dates_firm', 'state'} <= set(t):
        t = t[t['dates_firm'].astype('boolean').fillna(False) & t['state'].isin(('open', 'dates_set'))]
        for r in t.to_dict('records'):
            for k, said in (('opens', 'Takeover offer opens'), ('closes', 'Last day of the takeover offer')):
                day = pd.to_datetime(r[k], errors='coerce')
                if pd.notna(day) and ref <= day <= end and not any(x['isin'] == r['isin'] and x['what'] == said for x in rows):
                    rows.append({'kind': 'offer', 'date': day, 'isin': r['isin'], 'sym': r.get('symbol'), 'more': '', 'alt': r.get('company'), 'what': said})
    from screens.plain import holder_offers
    rows += holder_offers.days(ref, end)
    m = ctx.meetings
    if m is not None and not m.empty and {'meeting_date', 'results'} <= set(m):
        when = pd.to_datetime(m['meeting_date'], errors='coerce')
        for r in m[(when >= ref) & (when <= end) & m['results'].astype('boolean').fillna(False)].to_dict('records'):
            i = r.get('isin') if isinstance(r.get('isin'), str) else d['isin_of'].get(str(r.get('symbol')).upper())
            rows.append({'kind': 'results', 'date': pd.Timestamp(r['meeting_date']), 'isin': i, 'sym': r.get('symbol'), 'what': 'Board approves results', 'more': '', 'alt': r.get('company')})
    a = bse_events.all_ahead(ctx.actions, store.table('coming_actions'), store.table('bse_coming_actions'))
    if not a.empty and 'ex_date' in a:
        when = pd.to_datetime(a['ex_date'], errors='coerce')
        for r in a[(when >= ref) & (when <= end)].to_dict('records'):
            i = r.get('isin') if isinstance(r.get('isin'), str) else d['isin_of'].get(str(r.get('symbol')).upper())
            said = str(r.get('subject') or r.get('purpose') or '').strip()
            back = re.search(r'buy[\s-]*back', said, re.I)
            rows.append({'kind': 'offer' if back else 'other', 'date': pd.Timestamp(r['ex_date']), 'isin': i, 'sym': r.get('symbol'), 'what': 'Buyback: from this day a buyer is too late for it' if back else said, 'more': 'Last day to own it for this is the trading day before', 'alt': r.get('company')})
    out = pd.DataFrame(rows, columns=['kind', 'date', 'isin', 'sym', 'what', 'more', 'pct', 'value', 'alt', 'owners'])
    if out.empty:
        return out
    out['name'] = [name(ctx, i, a) for i, a in zip(out['isin'], out['alt'])]
    return out.drop_duplicates(['kind', 'date', 'isin', 'what']).sort_values(['date', 'pct'], ascending=[True, False], kind='stable').reset_index(drop=True)


def ribbon(ctx, x: pd.DataFrame) -> str:
    """Four weeks of coming-free shares: a bar's height is the share of the company; a diamond is a board meeting."""
    ref = looking_from(ctx)
    lk = x[(x['kind'] == 'lock') & x['pct'].notna()]
    mt = x[x['kind'] == 'meet']
    if lk.empty and mt.empty:
        return ''
    X = lambda d: 14 + (pd.Timestamp(d) - ref).days * 322 / AHEAD  # noqa: E731
    top = max(20.0, float(lk['pct'].max()) if len(lk) else 0)
    g = p.ln(0, 104, 350, 104, p.G)
    for k in range(3, AHEAD, 7):
        d = ref + pd.Timedelta(days=k)
        g += p.ln(X(d), 104, X(d), 109, p.G) + p.T(X(d), 124, w.day(d), 'middle', 400, p.M)
    by = lk.groupby('date')['pct'].max()
    for d, v in by.items():
        h = v / top * 76
        g += f'<rect x="{X(d) - 5:.1f}" y="{104 - h:.1f}" width="10" height="{h:.1f}" rx="2" fill="{p.W}"></rect>'
    for d in mt['date'].drop_duplicates():
        g += f'<path d="M{X(d):.1f} 91l7 7l-7 7l-7 -7z" fill="{p.I}"></path>'
    if len(lk):
        big = lk[~lk['owners'].eq(True)] if (~lk['owners'].eq(True)).any() else lk
        r = big.loc[big['pct'].idxmax()]
        a = min(max(X(r['date']), 70), 280)
        g += p.T(a, 104 - r['pct'] / top * 76 - 8, f'{str(r["name"])[:22]} {w.pct(r["pct"])}', 'middle', 600)
    return p.svg(130, g, 'Shares coming free by day, as a share of each company') + '<p class="sm" style="margin: 2px 0 4px">Bar: share of the company that can be sold from that day. Diamond: a board meeting.</p>'


def seen_key(prefix: str, *a) -> str:
    return prefix + '_' + '_'.join(str(x) for x in a)
