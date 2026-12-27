"""Ideas: which companies to read about first, research or avoid this week, and why (owner, 17 Dec 2026: "Which companies should I
track? Why? Never got such answer"; "Research and buy both as it is for personal usage"; "Existing pages stays, add new
page"). One card per company from insiders_clean/cards.py: what happened, why it matters, how far our record goes for
that kind of filing, and what to check first. The rules are fixed and versioned there; the nightly precompute stamps
each buy and avoid into ledger/ideas/ so the record can check them later. Every company of Rs 100 Cr and up; size and
liquidity never rank a card lower (Rs 1 lakh a stock)."""
from __future__ import annotations

import re

import pandas as pd
import streamlit as st
from data import store

from insiders_clean import cards
from insiders_clean.bse_events import unread_pledges
from screens import moves
from screens.ctx import load, need_data
from ui import ds, kit
from ui.kit import esc

SECTIONS = [
    ('buy', 'Worth reading',
     'A reason to read about the company, not a call to buy.'
     ' In the last 30 days a promoter bought near the 52-week high, or two or more decision-makers '
     'bought: the two strongest kinds in our ten-year test. Companies worth ₹500 Cr or more, past the decision bar, with nothing open.'),
    ('research', 'Research queue',
     'Insider buying of a weaker kind, in a company under ₹500 Cr or with a question open, or an investor buying 1% of the company or more in deals. The open question '
     'is the first line: answer it before buying.'),
    ('avoid', 'Avoid, or sell if you hold',
     'A director or KMP selling, a promoter group selling by choice, buying '
     'under a large pledge, a buy where no owner changed, or a stock on NSE\'s GSM, ESM or IBC list.'),
    ('not_a_signal', 'Big sales that are not signals',
     'Supply, not a view on the company: a sale placed with several buyers, a sale the 75% cap forces, a government stake sale.'),
    ('also_bought', 'Also bought',
     'Insider buying past the bar whose only question is a thin record for its kind or routine buying (owner, 18 Dec 2026). '
     'For reference: not a reason to buy on its own.'),
]
OPEN_WORD = {'buy': '', 'research': 'Open question', 'avoid': 'Why avoid', 'not_a_signal': 'Why it is not a signal'}
TONE = {'up': 'up', 'dn': 'dn', 'wn': 'wn', 'mut': 'mut'}
EVIDENCE_TONE = {'leaning_positive': 'up', 'drag': 'dn'}


def _closes(ctx) -> pd.DataFrame:
    """The daily closes of the companies with a buy in the cards' window only (the shared arrays, not another copy of the file)."""
    t, hist = ctx.eligible, store.price_history()
    if t is None or t.empty or not hist:
        return pd.DataFrame()
    want = set(t.loc[(t['side'] == 'BUY') & (t['seen'] > ctx.ref - pd.Timedelta(days=cards.WINDOW)), 'isin'].dropna()) & set(hist)
    return pd.concat([pd.DataFrame({'isin': i, 'date': hist[i][0], 'close': hist[i][1]}) for i in sorted(want)]) if want else pd.DataFrame()


@st.cache_data(ttl=3600, show_spinner=False, max_entries=2)
def _cards(_ctx, ref_key: str) -> pd.DataFrame:
    """Tonight's cards from the site's own tables (the same rules the nightly ledger step stamps)."""
    ctx = _ctx
    _, _, names = moves.lookups(ctx)
    return cards.build(cards.with_government_sales(ctx.eligible, ctx.trades, ctx.shareholding, ctx.prices), ctx.ref, ctx.shareholding, ctx.prices, ctx.deals, store.table('tradability'), ctx.results,
                       store.artifact('artifacts/track_summary.parquet'), names, bse_filed=store.table('bse_results_filed'),
                       history=_closes(ctx), pledges_unread=unread_pledges(store.table('bse_reg31'), ctx.encumbrances, ctx.trades, ctx.ref))


def _f(v):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return v if v == v else None


def _list(v) -> list:
    if v is None or isinstance(v, (str, float)):
        return []
    return list(v)


def _market(c: dict) -> str:
    """symbol · size · market cap · close · from the 52-week high · Rs 1 lakh buys N shares (trusted HTML)."""
    bits = [f'<span class="mono">{esc(str(c["nse_symbol"]))}</span>'] if c.get('nse_symbol') else []
    if isinstance(c.get('bucket'), str):
        bits.append(esc(c['bucket']))
    if _f(c.get('market_cap')) is not None:
        bits.append(kit.rupees(c['market_cap']))
    if _f(c.get('close')) is not None:
        bits.append(kit.price(c['close']))
    off = _f(c.get('pct_off_high'))
    if off is not None:
        bits.append('at the 52W high' if off > -0.005 else f'{off * 100:.0f}% from 52W high')
    if c.get('lakh_shares'):
        bits.append(f'₹1 lakh ≈ {int(c["lakh_shares"]):,} shares')
    return ' · '.join(bits)


def _paid(c: dict) -> str:
    """'They paid Rs X; now Rs Y, +z%' for a buy ('They sold at' for a sale); 'split-adjusted' only when a split or bonus
    came after the trade."""
    avg, close, move = _f(c.get('avg_price')), _f(c.get('close')), _f(c.get('move_since'))
    if avg is None:
        return ''
    verb = 'They sold at' if c.get('side') == 'SELL' else 'They paid'
    basis = ' (split-adjusted)' if c.get('split_adjusted') in (True,) and c.get('price_basis') == 'today' else ''
    if move is None or c.get('side') == 'SELL':
        return f'{verb} {kit.price(avg)}{basis}' + (f'; now {kit.price(close)}' if close is not None else '')
    return f'{verb} {kit.price(avg)}{basis}; now {kit.price(close)}, {move:+.1f}%'


def card_html(c: dict) -> str:
    """One company's card (trusted HTML; every value from the data is escaped)."""
    v = c['verdict']
    href = kit.company_href(c.get('nse_symbol')) if c.get('nse_symbol') else ''
    name = esc(str(c.get('company') or c.get('nse_symbol') or c['isin']))
    name = f'<a href="{esc(href, quote=True)}" target="_self">{name}</a>' if href else name
    chips = ''.join(f'<span class="chip {TONE.get(t, "mut")}">{esc(str(x))}</span>' for x, t in (tuple(ch) for ch in _list(c.get('chips'))))
    parts = [f'<div class="v4-idea-top"><div class="v4-idea-nm">{name}{chips}</div></div>',
             f'<div class="v4-idea-mk">{_market(c)}</div>']
    if c.get('label'):
        parts.append(f'<div class="v4-idea-lb">{esc(str(c["label"]))}</div>')
    if c.get('open') and OPEN_WORD.get(v):
        parts.append(f'<p class="v4-idea-open {v}"><b>{OPEN_WORD[v]}:</b> {esc(str(c["open"]))}.</p>')
    if c.get('what'):
        parts.append(f'<p class="v4-idea-what">{esc(str(c["what"]))}</p>')
    why = [x for x in _list(c.get('why')) if x]
    if why:
        parts.append('<ul class="v4-idea-why">' + ''.join(f'<li>{esc(str(x))}</li>' for x in why) + '</ul>')
    paid = _paid(c)
    if paid:
        parts.append(f'<p class="v4-idea-paid">{esc(paid)}</p>')
    if c.get('evidence'):
        tone = EVIDENCE_TONE.get(c.get('evidence_kind'), 'mut')
        parts.append(f'<p class="v4-idea-ev"><span class="chip {tone}">{esc(str(c.get("evidence_tag") or "Evidence"))}</span> '
                     f'{esc(str(c["evidence"]))}</p>')
    check = [x for x in _list(c.get('check')) if x]
    if check:
        parts.append('<p class="v4-idea-check"><b>Check first:</b> ' + ' '.join(esc(str(x)) for x in check) + '</p>')
    seen = pd.to_datetime(c.get('last_seen'), errors='coerce')
    if not pd.isna(seen):
        parts.append(f'<p class="v4-idea-seen">Last filing made public {kit.day(seen)}</p>')
    return f'<div class="v4-idea {v}">' + ''.join(parts) + '</div>'


def _why_short(text) -> str:
    """'thin record (+7.9% at 6 months)', 'routine (8 of 12 months)' from an also-bought card's reasons."""
    out = []
    for part in str(text or '').split('; '):
        m = re.match(r'routine buying \((\d+) of the 12 months', part)
        t = re.search(r'\(([+-][\d.]+)% against similar shares at 6 months', part)
        out.append(f'routine ({m.group(1)} of 12 months)' if m else f'thin record ({t.group(1)}% at 6 months)' if t
                   else 'no 6-month record' if part.startswith('no 6-month') else part)
    return '; '.join(x for x in out if x)


def also_html(x: pd.DataFrame) -> str:
    """The also-bought cards as one quiet table (trusted HTML; values from the data escaped)."""
    rows = []
    for c in x.to_dict('records'):
        sym = c.get('nse_symbol')
        name = esc(str(c.get('company') or sym or c['isin']))
        href = kit.company_href(sym) if sym else ''
        move = _f(c.get('move_since'))
        rows.append({'co': (f'<a href="{esc(href, quote=True)}" target="_self">{name}</a>' if href else name)
                     + (f' <span class="mono">{esc(str(sym))}</span>' if sym else ''),
                     'kind': esc(str(c.get('label') or '')), 'val': esc(kit.rupees(c['value'])) if _f(c.get('value')) is not None else '–',
                     'pct': f'{c["pct_of_company"]:.2f}%' if _f(c.get('pct_of_company')) is not None else '–',
                     'move': f'{move:+.1f}%' if move is not None else '–', 'why': esc(_why_short(c.get('open')))})
    return ds.list_html(rows, [ds.Col('co', 'Company'), ds.Col('kind', 'Kind', phone=False), ds.Col('val', 'Bought', right=True),
                               ds.Col('pct', '% of co.', right=True), ds.Col('move', 'Since paid', right=True, phone=False),
                               ds.Col('why', 'Why here')])


def _section(rows: pd.DataFrame, verdict: str, title: str, sub: str) -> None:
    x = rows[rows['verdict'] == verdict]
    ds.section(f'{title} ({len(x)})' if len(x) else title, sub)
    if verdict == 'also_bought' and not x.empty:
        with ds.inside(), st.expander(f'Show {len(x)} {"company" if len(x) == 1 else "companies"}'):
            st.html(also_html(x))
        return
    if x.empty:
        ds.empty('None this week.' if verdict != 'buy' else
                 'Nothing worth reading first this week: every insider buy past the bar has a question open (see the research queue).')
        return
    top = cards.MAX.get(verdict, 10)
    recs = x.to_dict('records')
    ds.html('<div class="v4-ideas">' + ''.join(card_html(c) for c in recs[:top]) + '</div>')
    if len(recs) > top:
        with ds.inside(), st.expander(f'{len(recs) - top} more, ranked lower'):
            st.html('<div class="v4-ideas">' + ''.join(card_html(c) for c in recs[top:]) + '</div>')


def render():
    ctx = load()
    if not need_data(ctx):
        return
    ref = ctx.ref
    rows = _cards(ctx, str(ref))
    n = cards.counts(rows)
    b, r, a, s, o = (n.get(k, 0) for k in ('buy', 'research', 'avoid', 'not_a_signal', 'also_bought'))
    ds.head('Ideas', f'<b>{b}</b> worth reading, <b>{r}</b> to research, <b>{a}</b> to avoid',
            [f'Insider filings of the 30 days to {kit.day(ref)}, bulk and block deals of 14, every company of ₹100 Cr and up. '
             'One card per company; the rules are fixed in advance and each first-section and avoid card is recorded nightly so the record '
             'can check them.'])
    ds.stats([('Worth reading', str(b), 'measured ahead, nothing open'),
              ('Research', str(r), 'one question open'),
              ('Avoid', str(a), 'a warning in the filings'),
              ('Not signals', str(s), 'big sales that are supply'),
              ('Also bought', str(o), 'thin record or routine')])
    if rows.empty:
        ds.section('This week')
        ds.empty('No insider buying or selling past the decision bar in the last 30 days, and no investor buying 1% of a '
                 'company in deals.')
    else:
        for verdict, title, sub in SECTIONS:
            _section(rows, verdict, title, sub)
    ds.section('How to read a card')
    ds.record('A card is a reason to look, not a forecast. The evidence line is how that kind of filing did against shares that trade '
              'about as much (average, after costs), over ten years where tested and in our own record otherwise: <a href="/track-record" target="_self">Evidence</a>. '
              'Results, pledges and the 75% cap are facts from our tables; outside context (a sector cycle, tariffs, a '
              f'lawsuit) is not in the data, so read the check line. Rules version {esc(cards.CARDS_VERSION)}.')
