"""New and exits: companies a fund house holds for the first time in our data, and holdings it sold out of or cut by 70% or more (owner,
28 Dec 2026: "one tab for new / fresh mutual fund entries in company, a fund entered first time. Similar exits"). Every row and every
reason a row was left out is worked out in the clean layer (insiders_clean/mf_holdings.entries_exits); this file only groups and says it."""
from __future__ import annotations

import pandas as pd
import streamlit as st
from data import store
from screens import facts
from screens.plain import common as c
from screens.plain.evidence import esc, frame, mon, num, plural
from ui import plain as p

from insiders_clean import plain_words as w
from insiders_clean.mf_holdings import EXIT_LEFT, FIRST_MIN_BEFORE, FIRST_MIN_CR

CUT = round((1 - EXIT_LEFT) * 100)
NEEDS = {'month', 'amc', 'isin', 'side', 'kind', 'left_out', 'shares_before', 'shares_prev', 'shares_now', 'value_cr', 'pct_of_company', 'data_from'}
OFFER = {'buyback': 'Company bought back shares', 'open offer': 'An open offer closed then', 'delisting offer': 'A delisting offer closed then'}
OFFER_WHY = 'A holder can give shares to such an offer without selling on the exchange. The files do not say which it was.'
# why a row that looks like a first buy or an exit is not listed, in the reader's words
LEFT = {'in': {'index': 'Bought by index funds only', 'back': 'Held before, sold, and bought again', 'small': f'Under {w.cr(FIRST_MIN_CR)}', 'hedged': 'Bought and sold forward at once', 'given': 'Given for other shares in a merger or split-up',
               'scheme unread': 'In a fund whose older files we have not read'},
        'out': {'index': 'Sold by index funds only', 'small': f'Under {w.cr(FIRST_MIN_CR)}', 'hedged': 'Sold forward, but still held', 'low': 'Already cut this far in an earlier month', 'scheme gone': 'In a fund missing from the latest file', 'stopped': 'Share no longer trades: merged or delisted',
                'joined': 'Shares probably joined into fewer, not sold'}}


def _some(names: list[str], n: int = 3) -> str:
    """'SBI', 'SBI and UTI', 'SBI, UTI and 3 more'."""
    if len(names) <= n:
        return ' and '.join([', '.join(names[:-1]), names[-1]] if len(names) > 1 else names)
    return f'{", ".join(names[:n - 1])} and {len(names) - n + 1} more'


def _line(r: dict, into: bool) -> str:
    """One house's part, said in full."""
    q = [f'{w.shares(r["shares_now"])} shares' if into else f'{w.shares(r["shares_before"])} shares at most ({mon(r["peak_month"], "%b %Y")}), {w.shares(r["shares_prev"])} a month before, {w.shares(r["shares_now"]) if r["shares_now"] else "none"} now']
    if not into and r['kind'] == 'cut':
        q[0] += f': {r["cut_pct"]:.0f}% cut'
    if num(r['value_cr']) is not None:
        q.append(w.cr(r['value_cr']) if into else f'{w.cr(r["value_cr"])} sold this month')
    if num(r['pct_of_company']) is not None:
        q.append(f'{w.pct(r["pct_of_company"])} of the company')
    t = esc(', '.join(q)) + '.'
    if r['schemes']:
        s = str(r['schemes']).split('; ')
        t += f'<br>{"Fund" if len(s) == 1 else "Funds"}: {esc(", ".join(s[:4]))}{f" and {len(s) - 4} more" if len(s) > 4 else ""}.'
    if into and r['index_held']:
        t += '<br>Its index funds held some already.'
    if into and r['new_scheme']:
        t += '<br>Held by a fund that is itself new in our files.'
    if into and r['house_from'] > r['data_from']:
        t += f'<br>We have this house only from {mon(r["house_from"], "%B %Y")}.'
    if r['house_gaps']:
        t += f'<br>{plural(int(r["house_gaps"]), "earlier month")} of this house {"is" if r["house_gaps"] == 1 else "are"} missing here.'
    return t


@st.cache_data(ttl=3600, show_spinner=False, max_entries=8)
def _moves(_ctx, ref_key: str, month: str | None = None) -> dict:
    """One month's rows, one a company and kind, the ones with most houses first. {} until the fund run has written the table."""
    ctx, t = _ctx, store.table('mf_entries_exits')
    if t.empty or not NEEDS <= set(t.columns):
        return {}
    from screens.company import _house_names
    from screens.company_glance import house_label
    names = _house_names()
    say = lambda k: house_label(k, names).replace(' Mutual Fund', '')  # noqa: E731
    months = sorted(t['month'].unique(), reverse=True)
    m = month if month in months else months[0]
    x = t[t['month'].eq(m)]
    ok = x[x['left_out'].fillna('').eq('')]
    ok = ok.assign(house=ok['amc'].map(say), tag=ok['kind'].where(~(ok['side'].eq('in') & ok['listed_new'].astype(bool)), 'listed'))
    syms, rows = facts.shared(ctx)['syms'], []
    for (tag, isin), g in ok.groupby(['tag', 'isin'], sort=False):
        g = g.sort_values('shares_now' if g['side'].iloc[0] == 'in' else 'shares_before', ascending=False)
        d, into = g.to_dict('records'), g['side'].iloc[0] == 'in'
        n, pct, v = len(d), num(g['pct_of_company'].sum(min_count=1)), num(g['value_cr'].sum(min_count=1))
        who, nm, h = [r['house'] for r in d], c.name(ctx, isin, d[0]['name']), c.href(ctx, isin)
        a = f'<b>{esc(_some(who))}</b>' + ('' if into else ' sold all' if tag == 'exit' else f' cut {d[0]["cut_pct"]:.0f}%' if n == 1 else f' cut {CUT}% or more')
        note = 'New shares from the company' if into and g['placed'].any() and tag == 'new' else OFFER.get(next((o for o in g['offer'] if o), ''), '')
        b = note or (w.cr(v) if into else f'{w.shares(g["shares_before"].sum())} to {w.shares(g["shares_now"].sum()) if tag == "cut" else "none"}')
        det = p.grid([(esc(r['house']), _line(r, into)) for r in d], one=True)
        if note:
            det += p.note(esc(OFFER_WHY if not into else 'The company sold shares straight to funds that month. This may be how the shares were got, not a purchase on the exchange.'))
        rows.append({'tag': tag, 'isin': isin, 'sym': f'{syms.get(isin) or ""} {" ".join(who)}', 'name': nm, 'right': w.pct(pct) if pct is not None else w.cr(v), 'a': a, 'b': esc(b), 'warn': bool(note) and not into,
                     'det': det + (p.btn(h, 'Open ' + nm) if h else ''), 'n': n, 'pct': pct or 0.0, 'Company': d[0]['name'], 'Month': m,
                     'What': {'new': 'First buy', 'listed': 'First buy, newly listed', 'exit': 'Sold all', 'cut': f'Cut {CUT}% or more'}[tag], 'Fund houses': '; '.join(who),
                     'Funds': '; '.join(dict.fromkeys(s for r in d for s in str(r['schemes']).split('; ') if s)), 'Shares at most before': g['shares_before'].sum(), 'Shares now': g['shares_now'].sum(), 'Value (Rs Cr)': v, '% of company': pct, 'Note': note})
    rows.sort(key=lambda r: (-r['n'], -r['pct']))
    r0 = x.iloc[0]
    left = {s: [(LEFT[s].get(k, k), int(n)) for k, n in x.loc[x['side'].eq(s) & x['left_out'].fillna('').ne(''), 'left_out'].value_counts().items()] for s in ('in', 'out')}
    return {'month': m, 'months': months, 'rows': rows, 'since': r0['data_from'], 'compared': int(r0['houses_compared']), 'gone': [say(k) for k in str(r0['houses_left'] or '').split(',') if k], 'left': left,
            'n': {k: sum(r['tag'] == k for r in rows) for k in ('new', 'listed', 'exit', 'cut')}}


def _title(d: dict) -> str:
    m = mon(d['month'], '%B')
    top = next((r for r in d['rows'] if r['tag'] == 'new'), None)
    if top and top['n'] > 1:
        return f'{w.count(top["n"], "fund house")} new to {top["name"]} in {m}'
    if top:
        return f'Fund houses are new to {plural(d["n"]["new"], "company", "companies")} in {m}'
    return f'No fund house is new to a listed company in {m}'


def head(ctx) -> str:
    d = _moves(ctx, c.key(ctx))
    return _title(d) if d else 'Fills after the next monthly fund run'


def _how(d: dict) -> str:
    since = mon(d['since'], '%B %Y')
    rules = [('First buy', f'The house holds the company now, and held none at any earlier month-end we have. Our files start in {since}, so it may have held it before that.'),
             ('Sold all, or cut', f'Measured from the most the house held at any month-end since {since}. We list it when {100 - CUT}% or less is left, in the month it falls that far. The rupees and the share of the company are what it sold in this month alone.'),
             ('Whose choice', 'Only funds where a manager picks the shares. Index funds and pension funds are left out.'),
             ('Size', f'Holdings of {w.cr(FIRST_MIN_CR)} and up, in companies worth ₹100 Cr and up.'),
             ('Not a trade', 'Splits, bonuses and mergers are allowed for, so none of them reads as buying or selling. Shares a fund has sold forward at the same time are not counted.'),
             ('Fund houses', f'{d["compared"]} compared. A house needs this month, the one before and at least {FIRST_MIN_BEFORE} earlier months.' + (f' Not compared: {esc(", ".join(d["gone"]))}.' if d['gone'] else ''))]
    t = p.grid(rules, one=True)
    for s, name in (('in', 'Looked like a first buy, not listed'), ('out', 'Looked like an exit, not listed')):
        if d['left'][s]:
            t += p.h2(name, 'How many holdings, and why.') + ''.join(p.row(a, f'{n:,}') for a, n in d['left'][s])
    return f'<details class="ru"><summary>How we count, and what is left out</summary>{t}</details>'


def render():
    ctx = c.ready()
    if ctx is None:
        return
    d = _moves(ctx, c.key(ctx), st.session_state.get('ne_month'))
    with p.page():
        if not d:
            p.show(p.h1('New to a fund, and sold out', 'Fills after the next monthly fund run.') + '<p class="t">This page needs a table that run has not written yet. Until then, Funds shows what moved in the month.</p>' + p.lnk('/funds', 'Funds', 'What mutual funds bought and sold'))
            return
        n, since = d['n'], mon(d['since'], '%B %Y')
        left, right = p.two()
        with left:
            p.show(p.h1(_title(d), f'Portfolios at the end of {mon(d["month"], "%B %Y")}. New means the first time since {since}, where our files start.'))
            if len(d['months']) > 1:
                st.selectbox('Month', d['months'], format_func=lambda x: mon(x, '%B %Y'), key='ne_month')
            p.show(f'<p class="t" style="margin-top: 14px">{plural(n["new"] + n["listed"], "company has", "companies have")} a fund house that held none in any earlier month we have. In {plural(len({r["isin"] for r in d["rows"] if r["tag"] in ("exit", "cut")}), "company", "companies")} a house sold all it had, or {CUT}% or more of it.</p>'
                   + p.note('A picture at the month’s end, filed up to 10 days later. Why a fund bought or sold is not known.') + _how(d))
        with right:
            p.listing('ne_' + d['month'], [('First buys', 'new', 'Most fund houses first, then the largest share of the company'), ('New listings', 'listed', 'Listed that month: mostly got in the offer, not bought on the exchange'), ('Sold all', 'exit', 'Most fund houses first. On the right, the share of the company sold this month'),
                                           (f'Cut {CUT}% or more', 'cut', 'From the most the house held to what is left. On the right, the share of the company sold this month')],
                      frame(d['rows'], ['Company', 'Month', 'What', 'Fund houses', 'Funds', 'Shares at most before', 'Shares now', 'Value (Rs Cr)', '% of company', 'Note']), 'Company or fund house', c.meta(ctx), csv=f'new-and-exits-{d["month"]}',
                      head='<div class="lh" style="grid-template-columns: 1fr auto"><span>Fund house</span><span>Of the company</span></div>')
            p.show(p.lnk('/funds', 'Funds', 'Everything mutual funds bought and sold in the month'))
