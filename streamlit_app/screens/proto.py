"""Prototype renders of the new design (owner, 13 Nov 2026: "Dense table: show rendering first", "Situations: render
first"). Hidden pages, real data, built from the clean tables only (the site never cleans). Not in the menu: the
current pages stay as they are until the owner has seen these.

Design (scratchpad brief SYNTHESIS, agreed by all three briefs): dense tables, one primary number per row, the
context number beside it, evidence on every row, a freshness strip on top, noise counted in one line.
"""
from __future__ import annotations

import re

import pandas as pd
import streamlit as st
from data import store

from insiders_clean import ideas
from screens import moves, page_charts
from screens.ctx import load, looking_from, need_data, split_since
from ui import charts, dates, kit, v4
from ui.kit import esc

DAYS = 7
# On Today a SAST filing made public more than this many days after its trade is counted, not listed: it is on Stakes,
# with the amber "late" chip at the same 14 days (13 Nov 2026 at 30; 14 from 19 Nov 2026, docs/DESIGN_V3.md)
SAST_LATE_DAYS = 14


def _unconfirmed(stream: str) -> str:
    """' NSE returned no rows ...' when the last nightly run marked this stream empty over a week or more
    (run_daily: empty_unconfirmed, C4): an empty table is then not "nothing happened"."""
    try:
        e = (store.events_report().get('streams') or {}).get(stream) or {}
    except Exception:  # noqa: BLE001 -- the report is optional
        return ''
    return (' NSE returned no rows for this window on the last run: empty, not confirmed as no events.'
            if e.get('empty_unconfirmed') else '')


def _strip(ctx, parts: list[str]) -> None:
    """What the page reads, in one grey line under its head (ui/v4.py `v4-meta`). The day is in the bar above every page."""
    if parts:
        st.html('<p class="v4-meta v4-strip">' + ' · '.join(parts) + '</p>')


def _table(cols: list[tuple[str, str, str]], rows: list[dict], cls: str = '') -> str:
    """cols: (key, label, align 'l'|'r'). Cell values are trusted HTML built here (names escaped)."""
    head = ''.join(f'<th class="{a}">{esc(lbl)}</th>' for _, lbl, a in cols)
    body = ''.join('<tr>' + ''.join(f'<td class="{a}">{r.get(k, "") or ""}</td>' for k, _, a in cols) + '</tr>' for r in rows)
    return f'<div class="dt-wrap"><table class="dt {cls}"><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'


def _num(v, fmt='{:,.2f}', dash='–'):
    return fmt.format(v) if kit._finite(v) is not None else f'<span class="mute">{dash}</span>'


def _chip(text: str, tone: str = '') -> str:
    return f'<span class="dt-chip {tone}">{esc(text)}</span>'


def _today(ctx, r: dict, price, day):
    """A price filed on `day` on the basis of today's close (a split, bonus, demerger or rights issue since)."""
    if kit._finite(price) is None:
        return None
    return price * float(split_since(pd.DataFrame({'isin': [r.get('isin')], 'd': [day]}), ctx.prices, 'd').iloc[0])


def _company(name, sym) -> str:
    href = kit.company_href(sym)
    nm = esc(str(name or sym or ''))
    return (f'<a href="{esc(href, quote=True)}" target="_self">{nm}</a>' if href else nm) + \
        (f'<span class="sym">{esc(str(sym))}</span>' if isinstance(sym, str) and sym else '')


# ---- Today: one dense table ------------------------------------------------------------------------------------------

def _more(path: str, text: str) -> str:
    return f'<p class="dt-foot"><a href="/{path}" target="_self">{esc(text)} →</a></p>'


def _nm(r, names) -> str:
    return str(names.get(r.get('isin')) or r.get('company') or r.get('nse_symbol') or '')


def share_word(x: float) -> str:
    """A share of a total in plain words, only as strong as the number (97% read as "three quarters", 27 Dec 2026)."""
    return ('all' if x >= 0.995 else 'nearly all' if x >= 0.93 else 'about nine tenths' if x >= 0.86 else 'about four fifths' if x >= 0.78
            else 'about three quarters' if x >= 0.71 else 'about two thirds' if x >= 0.63 else 'more than half')


def today_headline(d: pd.DataFrame, names: dict) -> tuple[str, str]:
    """(headline, the line under it) for Today, in words, from the period's insider decisions (owner, 19 Nov 2026: "lacks
    actionable information"; the page answers what happened before it lists rows)."""
    if d is None or d.empty:
        return 'No promoter or director decision past the bar this week', ''
    b, s = d[d['side'] == 'BUY'], d[d['side'] == 'SELL']
    vb, vs = float(b['value'].sum()), float(s['value'].sum())
    head = f'Promoters and directors bought <b>{esc(kit.rupees(vb))}</b> and sold <b>{esc(kit.rupees(vs))}</b>'
    sub = []
    if not s.empty and vs > 0:
        top = s.sort_values('value', ascending=False).iloc[0]
        share = top['value'] / vs
        if share >= 0.5:
            head += f'; {share_word(share)} of the selling is {esc(_nm(top, names))}'
    if not b.empty:
        bb = b.sort_values('pct_of_company', ascending=False).iloc[0]
        sub.append(f'The largest bet against its company\'s size: {_nm(bb, names)}, {bb["pct_of_company"]:.2f}% of the company '
                   f'({kit.rupees(bb["value"])}).')
        big = b.sort_values('value', ascending=False).iloc[0]
        if big['isin'] != bb['isin']:
            sub.append(f'The largest in rupees: {_nm(big, names)}, {kit.rupees(big["value"])} ({big["pct_of_company"]:.2f}%).')
    return head, ' '.join(sub)


def _qa(question: str, answer: str, why: str = '', anchor: str = '') -> None:
    from ui import v4
    st.html(v4.question_html(question, answer, why, anchor))


def _names_list(rows: list[str], n: int = 2) -> str:
    # each name once ("Happy Forgings and Happy Forgings": two promoter sales of one company, 19 Nov 2026)
    rows = list(dict.fromkeys(r for r in rows if r))[:n]
    return ', '.join(esc(r) for r in rows[:-1]) + (' and ' if len(rows) > 1 else '') + esc(rows[-1]) if rows else ''


def _funds_answer(upto=None) -> tuple[str, str]:
    """(answer, why) from the fund houses' latest month-end (the latest ended by `upto` when given), '' when not
    collected yet."""
    try:
        st_ = store.table('mf_stock_month')
    except Exception:  # noqa: BLE001 -- the table is optional until the first collection
        return '', ''
    if st_ is None or st_.empty or 'month' not in st_:
        return '', ''
    if upto is not None:   # a past day picked on Today: the month-ends that had ended by then
        ends = st_['month'].map(lambda v: pd.Period(v, 'M').end_time.normalize() if pd.notna(v) else pd.NaT)
        st_ = st_[ends <= pd.Timestamp(upto)]
        if st_.empty:
            return '', ''
    from screens.funds_logic import every_scheme
    st_ = every_scheme(st_)   # every scheme, index funds too (owner, 13 Dec 2026)
    m = st_['month'].max()
    x = st_[st_['month'] == m]
    up = x[x['active_net_cr'].gt(0)].sort_values('active_net_cr', ascending=False)['name'].head(3).tolist()
    dn = x[x['active_net_cr'].lt(0)].sort_values('active_net_cr')['name'].head(2).tolist()
    label = pd.Period(m, 'M').strftime('%B')
    ans = (f'Bought most: {_names_list(up, 3)}' if up else 'No net buying') + (f'; sold most: {_names_list(dn, 2)}' if dn else '')
    return ans, f'Every scheme\'s month-end holdings, index funds and ETFs too, {label} against the month before.'


def today():
    """Today as questions and answers (owner, 19 Nov 2026: "lacks actionable information", "make redesign rendering
    first"; mock of 19 Nov): a headline sentence, then each question answered in one line before its rows. Same data
    and the same bars as before; only the order and the words are new."""
    ctx = load()
    if not need_data(ctx):
        return
    # a past day (owner, 19 Nov 2026: "a date selector ... must be present"): the page is then the 7 days to that day
    lo, hi = dates.bounds(ctx.eligible['seen'], hi=ctx.ref)
    ref = pd.Timestamp(dates.day_picker('today', lo, hi))
    past = ref < pd.Timestamp(ctx.ref)
    px, _, names = moves.lookups(ctx)
    d, clubbed = _decisions(ctx, DAYS, ref)
    dl = ctx.deals
    dl = dl[(dl['date'] > ref - pd.Timedelta(days=DAYS)) & (dl['date'] <= ref)] if not dl.empty else dl
    # Deals in every company the site shows (Rs 100 Cr and up), ranked by % of the company (owner, 17 Dec 2026: "drop
    # the 500 Cr gate"; from 13 Nov only companies of Rs 500 Cr and up were on Today, because ranking by % of the company
    # had put SME stocks traded between the same two funds at the top).
    drows, churn, small = _deal_rows(dl) if not dl.empty else ([], 0, 0)
    drows.sort(key=lambda x: -(kit._finite(x['pct']) or 0))
    srows = []
    sa, n_late, n_held = _today_sast(ctx.sast, ref)
    if sa is not None and not sa.empty:
        srows, _, _ = _sast_rows(sa, names)
        srows = [r for r in srows if r['cross']]   # on Today: only holders crossing a threshold
    _strip(ctx, [f'showing the 7 days to <b>{ref:%d %b %Y}</b>' + (' (a past day)' if past else ''),
                 'NSE + BSE copies merged', 'noise counted, not listed'])
    head, sub = today_headline(d, names)
    st.html(v4.head_html('', head, sub or '', eyebrow_html=f'Today · the 7 days to {ref:%d %b %Y}')
            + '<div class="qa-toc"><a href="#money-in">Who put real money in?</a><a href="#money-out">Who is getting out?</a>'
            '<a href="#blocks">Where did big blocks change hands?</a><a href="#thresholds">Who crossed a threshold?</a>'
            '<a href="#funds">What did fund managers do?</a><a href="#record">Has this worked before?</a></div>')
    try:   # the market's direction, one line (market_flows: NSE provisional, NSDL, SEBI; each with its own date)
        from screens.market_flows import flows_line
        mf = store.table('market_flows')
        if past and mf is not None and not mf.empty and 'date' in mf:   # nothing after the day shown
            mf = mf[pd.to_datetime(mf['date'], errors='coerce') <= ref]
        fl = flows_line(mf)
    except Exception:  # noqa: BLE001 -- optional until the first collection
        fl = ''
    if fl:
        st.html(f'<p class="qa-why"><b>Market:</b> {esc(fl)}.</p>')
    b = d[d['side'] == 'BUY'].sort_values('pct_of_company', ascending=False) if not d.empty else d
    s_ = d[d['side'] == 'SELL'].sort_values('pct_of_company', ascending=False) if not d.empty else d
    summary = store.artifact('artifacts/track_summary.parquet')

    # 1. buying
    if b.empty:
        _qa('Who put real money in?', 'No buy past the bar', anchor='money-in')
    else:
        over = int(b['pct_of_company'].ge(0.5).sum())
        big = b.sort_values('value', ascending=False).iloc[0]
        why = (f'{len(b)} promoter or director buying {"decision" if len(b) == 1 else "decisions"} past the bar'
               + (f'; {over} over 0.5% of their company' if over else '')
               + f'. By rupees {_nm(big, names)} leads ({kit.rupees(big["value"])}, {big["pct_of_company"]:.2f}% of the company).')
        _qa('Who put real money in?', _names_list([_nm(r, names) for r in b.head(3).to_dict('records')], 3), why, 'money-in')
        st.html(_insider_table(ctx, b.head(10), px, names, sort='pct_of_company'))
    st.html(_more('insiders', f'All {len(d)} decisions, {clubbed} smaller clubbed'))

    # 2. selling
    if s_.empty:
        _qa('Who is getting out?', 'No sale past the bar', anchor='money-out')
    else:
        first = int(pd.to_numeric(s_['prior_months'], errors='coerce').eq(0).sum()) if 'prior_months' in s_ else 0
        why = (f'{len(s_)} {"sale" if len(s_) == 1 else "sales"} past the bar, {kit.rupees(s_["value"].sum())} in all'
               + (f'; {first} the first in 12 months' if first else '') + '.')
        _qa('Who is getting out?', _names_list([_nm(r, names) for r in s_.head(2).to_dict('records')]), why, 'money-out')
        st.html(_insider_table(ctx, s_.head(8), px, names, sort='pct_of_company'))

    # 3. blocks
    if drows:
        t0 = drows[0]
        nm0 = names.get(t0.get('isin')) or t0.get('company') or ''
        _qa('Where did big blocks change hands?', f'{esc(str(nm0))}: {t0["pct"]:.2f}% of the company' if kit._finite(t0.get('pct')) is not None
            else esc(str(nm0)),
            f'{len(drows)} deals of ₹1 Cr and over, largest first by share of the company.',
            'blocks')
    else:
        _qa('Where did big blocks change hands?', 'No deal of ₹1 Cr or more', anchor='blocks')
    st.html(_deal_table(drows, names, limit=10))
    st.html(_more('deals', f'All deals; here {churn} market-maker legs and {small} under ₹1 Cr clubbed'))

    # 4. thresholds
    left = [f'{n_late} made public over {SAST_LATE_DAYS} days after the trade'] if n_late else []
    left += [f'{n_held} held back (a lender\'s trustee, a law firm filing, or a whole promoter stake out as "Others")'] if n_held else []
    _qa('Who crossed a threshold?', f'{len(srows)} {"holder" if len(srows) == 1 else "holders"} crossed 5, 10, 15, 20, 25, 50 or 75%'
        if srows else 'No holder crossed a threshold', ('; '.join(left).capitalize() + ', on the Stakes page.') if left else '', 'thresholds')
    if srows:
        st.html(_table(SAST_COLS, srows[:10]))
    st.html(_more('stakes', 'All stake changes and pledges'))

    # 5. funds
    fa, fw = _funds_answer(ref if past else None)
    _qa('What did fund managers do last month?', fa or 'Not collected yet',
        fw or 'The fund houses\' month-end portfolios are being added; until then fund buying shows only in bulk and block deals.', 'funds')
    st.html(_more('funds', 'Funds: bought, sold, new positions and exits'))

    # 6. record
    lines = [f'{k}: {moves.record(k, summary)[0]}' for k in ('Promoter buying', 'Director or KMP buying', 'Promoter selling')
             if moves.record(k, summary)[0]]
    _qa('Has this worked before?', 'Measured on our own filings since Oct 2025' if lines else 'Not measured yet',
        ' · '.join(lines) or 'The record is built nightly from the filings and prices we hold.', 'record')
    st.html(_more('track-record', 'Evidence: every signal, its cases and returns after costs'))
    st.html(_more('situations', 'Open offers, buybacks, rights and raises'))


def _today_sast(sa, ref):
    """(SAST rows for Today, how many were left to Stakes as late, how many held back). Today is what was made public
    in the last DAYS days (the filing's broadcast time, as before); of those, a filing made public more than
    SAST_LATE_DAYS after its trade is old news here, and a row the clean layer holds back (`held_back_reason`,
    insiders_clean/sast.py: a lender's trustee, an encumbrance mode, a law firm, a whole promoter stake out as "Others")
    is not a holder's move. Both are counted and stay on Stakes."""
    if sa is None or sa.empty:
        return sa, 0, 0
    sa = sa.assign(_f=pd.to_datetime(sa['broadcast_ts'], errors='coerce', format='mixed'))
    sa = sa[(sa['_f'] > ref - pd.Timedelta(days=DAYS)) & (sa['_f'] <= ref + pd.Timedelta(days=1))]
    filed = sa['_f'].dt.tz_localize(None) if getattr(sa['_f'].dt, 'tz', None) is not None else sa['_f']
    lag = filed.dt.normalize() - pd.to_datetime(sa.get('trade_date_to'), errors='coerce')
    late = lag.dt.days.gt(SAST_LATE_DAYS)
    held = sa['held_back_reason'].notna() if 'held_back_reason' in sa else pd.Series(False, index=sa.index)
    return sa[~late & ~held], int(late.sum()), int((held & ~late).sum())


def _decisions(ctx, days: int, end=None):
    """Insider decisions past the bar in the `days` days to `end` (the as-of date when not given; buys:
    ideas._qualifies; sells: promoters past it, others from ideas.BIG_VALUE), and how many were clubbed below it."""
    ref = pd.Timestamp(end) if end is not None else ctx.ref
    frames, clubbed = [], 0
    for side in ('BUY', 'SELL'):
        d = ideas.decisions(ctx.eligible, ref, side, ctx.shareholding, days)
        if d.empty:
            continue
        pg = d['promoter_group'].astype(bool)
        keep = ideas._qualifies(d) if side == 'BUY' else (pg & ideas._qualifies(d)) | (~pg & (d['value'] >= ideas.BIG_VALUE))
        clubbed += int((~keep).sum())
        frames.append(d[keep].assign(side=side))
    d = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
    return (pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()), clubbed


def _period(key: str, default: str = '7 days') -> int:
    opts = {'7 days': 7, '30 days': 30, '90 days': 90}
    pick = st.segmented_control('Period', list(opts), default=default, key=key, label_visibility='collapsed') or default
    return opts[pick]


def _range(ctx, key: str, *cols, default: str = '1w') -> dates.Range:
    """The shared date control (ui/dates.py) over these date columns, to the data's as-of date."""
    return dates.range_picker(key, *dates.bounds(*cols, hi=ctx.ref), default=default)


def insiders():
    ctx = load()
    if not need_data(ctx):
        return
    r = _range(ctx, 'insiders', ctx.eligible['seen'])
    _insider_page(r, f'Insider trades · {dates.describe(r)}')


SORTS = {'% of company': 'pct_of_company', '₹ value': 'value'}


def _sort_by(key: str) -> str:
    """The insider tables' order (owner, 14 Nov 2026: "% of company" kept as the default; "₹ value" one click away, so
    Havells' Rs 303 Cr is not under an Rs 80 lakh buy in a small company)."""
    pick = st.segmented_control('Sort', list(SORTS), default='% of company', key=key, label_visibility='collapsed') or '% of company'
    return SORTS[pick]


def _insider_page(r: dates.Range, title: str):
    ctx = load()
    px, hold, names = moves.lookups(ctx)
    d, clubbed = _decisions(ctx, r.days, r.end_ts)
    n_buy = int((d['side'] == 'BUY').sum()) if not d.empty else 0
    n_sell = int((d['side'] == 'SELL').sum()) if not d.empty else 0
    v_buy = d.loc[d['side'] == 'BUY', 'value'].sum() if not d.empty else 0
    v_sell = d.loc[d['side'] == 'SELL', 'value'].sum() if not d.empty else 0
    _strip(ctx, [f'insider filings made public {esc(dates.label(r))}', 'NSE + BSE copies merged', 'open-market trades only'])
    st.html(v4.head_html('', esc(title)) + v4.tiles_html([
        ('Buying', kit.rupees(v_buy), f'{n_buy} decisions', 'up'), ('Selling', kit.rupees(v_sell), f'{n_sell} decisions', 'down'),
        ('Clubbed', str(clubbed), 'below the size bar')]))
    if d.empty:
        st.html(f'<p class="dt-empty">No open-market insider decisions above the bar, {esc(dates.describe(r))}.</p>')
        return
    _insider_glance(ctx, r, d, names, v_buy, v_sell)
    sort = _sort_by('dt_ins_sort')
    summary = store.artifact('artifacts/track_summary.parquet')
    for side, q, rec in (('BUY', 'Who is putting money in?', 'Promoter buying'), ('SELL', 'Who is getting out?', 'Promoter selling')):
        x = d[d['side'] == side].sort_values(sort, ascending=False)
        if x.empty:
            _qa(q, 'No buy past the bar' if side == 'BUY' else 'No sale past the bar')
            continue
        st.html(f'<h2 class="dt-h2">{esc(q)}</h2><p class="qa-answer">'
                + _names_list([_nm(r, names) for r in x.head(3).to_dict('records')], 3) + '</p>'
                + f'<p class="qa-why">{esc(insider_why(x, px, ctx, side))}</p>')
        line = moves.record(rec, summary)[0]
        if line:
            st.html(f'<p class="qa-why">Measured on our filings: {esc(line)}.</p>')
        st.html(_insider_table(ctx, x, px, names, sort=sort))
    v4.foot(f'<p class="dt-foot">Clubbed: <b>{clubbed}</b> smaller decisions under ₹{ideas.MIN_VALUE / 1e5:.0f} L or '
            f'{ideas.MIN_PCT:g}% of the company. Pledges, inter-se transfers, ESOP and gifts are not trades and are not counted here. '
            '"Since" = last close against the average price paid, adjusted for splits. "First in 12 months": no promoter-group entity (for a director or KMP, the same person) traded this company on this side in the 12 months before; "routine": in 6 or more of those months. An amber "to / from" names the other side when the trade '
            'was one side of a matched bulk or block deal: a negotiated sale or purchase, not the open market; "placed with N buyers" when a promoter\'s sale went to several named buyers at one price that day. Holding Δ = shares traded against the promoter group\'s '
            'stake in the latest shareholding pattern (promoters), or the person\'s own holding before (directors, KMP).</p>')


def _insider_glance(ctx, r: dates.Range, d, names, v_buy, v_sell) -> None:
    """Bought or sold at a glance (owner, 19 Nov 2026): the range's buying against its selling, the net day by day, and
    the companies with the largest net bets against their size. Promoters, directors and KMP, open market only."""
    split = charts.buy_sell_split(v_buy, v_sell)
    daily = page_charts.insider_daily_net(ctx.eligible, r.start_ts, r.end_ts)
    strip = charts.flow_strip(list(daily['day']), list(daily['net'])) if len(daily) else ''
    net = page_charts.insider_net_by_company(d, names)
    bars = charts.diverging_bar(net, 'company', 'net_pct', fmt=page_charts.pct_arrow, tag='tag', limit=15)
    if not (split or strip or bars):
        return
    out = ['<div class="cg-glance"><h2 class="dt-h2">Bought or sold? <span>promoters, directors and KMP · open market · '
           f'{esc(dates.describe(r))}</span></h2>']
    if split:
        out.append(split + '<p class="chart-cap">The decisions past the size bar, in rupees (the figures above).</p>')
    if strip:
        days_net = daily.dropna(subset=['net'])
        hi, lo = days_net.loc[days_net['net'].idxmax()], days_net.loc[days_net['net'].idxmin()]
        cap = []
        if hi['net'] > 0:
            cap.append(f'most bought on {kit.day(hi["day"], with_year=False)} ({kit.rupees(hi["net"], signed=True)})')
        if lo['net'] < 0:
            cap.append(f'most sold on {kit.day(lo["day"], with_year=False)} ({kit.rupees(lo["net"], signed=True)})')
        out.append('<h3>Net buying, day by day <span>by the day the filing was made public; every size, the clubbed ones too</span></h3>'
                   + strip + (f'<p class="chart-cap">Net {"; ".join(esc(c) for c in cap)}. An empty day had no filing.</p>' if cap else ''))
    if bars:
        n = len(net[net['net_pct'].ne(0)])
        out.append('<h3>Largest net bets against company size <span>% of the company bought less sold'
                   + (f' · the 15 largest of {n}' if n > 15 else '') + '</span></h3>' + bars)
    st.html(''.join(out) + '</div>')


def insider_why(x: pd.DataFrame, px: dict, ctx, side: str) -> str:
    """One line under an Insiders answer: how many, how much, how many the first in 12 months or routine, and (buys)
    how many trade below the price the insiders paid."""
    n, v = len(x), kit.rupees(x['value'].sum())
    pm = pd.to_numeric(x['prior_months'], errors='coerce') if 'prior_months' in x else pd.Series(dtype=float)
    first, routine = int(pm.eq(0).sum()), int(pm.ge(ideas.ROUTINE_MONTHS).sum())
    word = 'buy' if side == 'BUY' else 'sale'
    out = f'{n} {word}{"s" if n != 1 else ""} past the bar, {v} in all'
    out += f'; {first} the first in 12 months' if first else ''
    out += f'; {routine} routine (traded in most of the 12 months before)' if routine else ''
    if side == 'BUY':
        below = 0
        for r in x.to_dict('records'):
            _, move = moves._paid_now(ctx, r['isin'], r['avg_price'], r['trade_to'], (px.get(r['isin']) or {}).get('latest_close'),
                                      r.get('price_basis', 'trade'))
            below += int(move is not None and move < 0)
        out += f'; {below} now trade below what the insiders paid' if below else ''
    return out + '.'


def day_multiple(value, adv) -> float | None:
    """How many of the stock's usual trading days the value equals (value / average daily traded value, 20 sessions)."""
    v, a = kit._finite(value), kit._finite(adv)
    return v / a if v is not None and a is not None and a > 0 else None


def _first_words(isin, ref) -> str:
    """'first in 12 months', or for a stock with under a year of prices the months there are (Varmora listed on 29 Sep 2026)."""
    h = store.price_history().get(isin)
    first = pd.Timestamp(h[0][0]) if h is not None and len(h[0]) else None
    if first is None or first <= pd.Timestamp(ref) - pd.Timedelta(days=365):
        return 'first in 12 months'
    return f'first since listing, {kit.day(first)}'


def _insider_table(ctx, d, px, names, company_col=True, sort: str = 'pct_of_company') -> str:
    # % of company first (the comparable size), then rupees
    d = d.sort_values(['side', sort], ascending=[True, False], kind='stable')
    rows = []
    for r in d.to_dict('records'):
        p = px.get(r['isin']) or {}
        _, move = moves._paid_now(ctx, r['isin'], r['avg_price'], r['trade_to'], p.get('latest_close'), r.get('price_basis', 'trade'))
        lag = (pd.Timestamp(r['last']).normalize() - pd.Timestamp(r['trade_to']).normalize()).days if pd.notna(r['trade_to']) else None
        buy = r['side'] == 'BUY'
        who_kind = 'Promoter' if r['promoter_group'] else 'Director/KMP'
        own = r.get('group_change') if r['promoter_group'] and kit._finite(r.get('group_change')) is not None else (
            None if r['promoter_group'] else r.get('own_change'))
        rows.append({
            'co': _company(names.get(r['isin']) or r['company'], r['nse_symbol']),
            # on a phone only the side shows (the role word is .ph), so the value and "since" fit
            'sig': f'<span class="dt-chip {"up" if buy else "dn"}"><span class="ph">{esc(who_kind)} </span>{"buy" if buy else "sell"}</span>',
            'who': esc(moves._short_who(r)) + (f' <span class="mute">+{len(r["people"]) - 1}</span>' if len(r['people']) > 1 else ''),
            # a trade that is one side of a matched bulk/block deal: the other side, as the exchange named it (13 Nov 2026)
            # routine (traded in most of the 12 months before) or the first in 12 months; the product window starts 8 Oct 2025
            'hist': (' ' + _chip(f'routine · {r["prior_months"]} of 12 months', '') if r.get('prior_months', 0) >= ideas.ROUTINE_MONTHS
                     else ' ' + _chip(_first_words(r['isin'], ctx.ref), 'up' if buy else 'dn') if r.get('prior_months') == 0 else '')
                    + (' ' + _chip(f'also {"sold" if buy else "bought"} {kit.rupees(r["before_other_value"])} in the {ideas.BEFORE_DAYS} days before', 'wn')
                       if (kit._finite(r.get('before_other_value')) or 0) >= ideas.MIN_VALUE else ''),
            # a sale placed with several buyers at one price (promoter_group._placements)
            'place': (' ' + _chip(f'placed with {len(r["placement_buyers"])} buyers at ₹{r["avg_price"]:,.0f}', 'wn')
                      if isinstance(r.get('placement_buyers'), list) and r['placement_buyers'] else ''),
            'cross': ((' ' + _chip(('to ' if not buy else 'from ') + str(r['cross_with'][0])[:40] + (' +' + str(len(r['cross_with']) - 1)
                                    if len(r['cross_with']) > 1 else ''), 'wn')) if isinstance(r.get('cross_with'), list) and r['cross_with'] else ''),
            # the same decision-maker also traded the other way in the period: the row is the net (17 Dec 2026, Skipper)
            'net': (' ' + _chip(moves.net_of(r), 'wn')) if moves.net_of(r) else '',
            # shares, average price and value are separate columns (owner, 28 Nov 2026: "have qty, price etc separate")
            'sh': esc(kit.shares(r['shares'])) if kit._finite(r.get('shares')) is not None else '–',
            'val': esc(kit.rupees(r['value'])),
            'pct': _num(r['pct_of_company'], '{:.2f}%'),
            # the decision's value against the stock's usual day of trading (owner, 19 Nov 2026: how much of the market's
            # liquidity the insider took); blank where the price summary has no traded value for the stock
            'adv': _num(day_multiple(r['value'], p.get('adv_20d')), '{:.1f}×'),
            # the promoter group's stake is the base for a promoter decision, the person's own for a director (13 Nov)
            'own': _num(own, '{:+.1f}%') if buy else _num(-own if kit._finite(own) is not None else own, '{:+.1f}%'),
            # on today's basis where a split or bonus came in or after the trades (17 Dec 2026, Kapston), so it compares with the close
            'avg': _num(r['avg_price'], '₹{:,.1f}') + (' <span class="mute" title="Shares and price on today\'s basis after a split or bonus">adj.</span>'
                                                       if r.get('split_adjusted') and kit._finite(r.get('avg_price')) is not None else ''),
            'since': (f'<span class="{("up" if move > 0 else "dn" if move < 0 else "") if buy else ""}">{move:+.1f}%</span>' if move is not None else '<span class="mute">–</span>'),
            'days': str(r['days']),
            'when': esc(kit.day(r['trade_to'], with_year=False)) if pd.notna(r['trade_to']) else '–',
            'filed': esc(kit.day(r['last'], with_year=False)) + (' ' + _chip(f'{lag}d late', 'wn') if lag is not None and lag >= moves.LATE_DAYS else ''),
            'ev': f'<span class="ev" title="{r["filings"]} exchange filing(s), NSE and BSE copies merged">×{r["filings"]}</span>',
        })
    # ' ph': off at phone width (dt.css), so a phone shows who, how much, how big and what since without scrolling
    for x in rows:   # history and the counterparty ride with the signal and who
        x['sig'] += x.pop('hist', '')
        x['who'] += x.pop('cross', '') + x.pop('place', '') + x.pop('net', '')
    cols = [('co', 'Company', 'l'), ('sig', 'Signal', 'l'), ('who', 'Who', 'l ph'), ('sh', 'Shares', 'r ph'), ('avg', 'Avg price', 'r ph'), ('val', '₹ value', 'r'),
            ('pct', '% of co.', 'r'), ('adv', '× a day\'s trade', 'r ph'), ('own', 'Holding Δ', 'r ph'), ('since', 'Since', 'r'),
            ('days', 'Days', 'r ph'), ('when', 'Last trade', 'r ph'), ('filed', 'Filed', 'r ph'), ('ev', 'Filings', 'l ph')]
    if not company_col:
        cols = [c for c in cols if c[0] != 'co']
    return _table(cols, rows)


# ---- Situations: offers, buybacks, delistings, raises -----------------------------------------------------------------

def _days_left(close, ref) -> int | None:
    c = pd.to_datetime(close, errors='coerce')
    return None if pd.isna(c) else int((c.normalize() - pd.Timestamp(ref).normalize()).days)


def situations():
    ctx = load()
    if not need_data(ctx):
        return
    ref = pd.Timestamp(ctx.ref)
    px, _, names = moves.lookups(ctx)
    t, rt, q, pf = store.table('tenders'), store.table('rights'), store.table('qip'), store.table('preferential')
    # one range for every table (owner, 19 Nov 2026); before it, tenders and preferential 60 days, rights and QIPs 120
    rg = _range(ctx, 'situations', *(f[c] for f, c in ((t, 'offer_close'), (rt, 'allotment_date'), (q, 'allotment_date'),
                                                        (pf, 'allotment_date')) if f is not None and not f.empty and c in f),
                default='3m')
    rng = esc(dates.describe(rg))
    _strip(ctx, [f'showing {esc(dates.label(rg))}', 'NSE tender offers', 'rights, QIP and preferential listings', 'prices: last close'])
    st.html(v4.head_html('', 'Situations', 'Offers you can tender into, and capital raised, '
                         'with the arithmetic done. Spread = offer price against the last close.'))

    # Tender offers: open now (when the range runs to the data's date), and closing inside the range
    if not t.empty:
        t = t.assign(_close=pd.to_datetime(t['offer_close'], errors='coerce'), _open=pd.to_datetime(t['offer_open'], errors='coerce'))
        live_now = (t['status'] == 'active') & (rg.end_ts >= ref)
        t = t[live_now | rg.mask(t['_close'])].sort_values(['_close'], ascending=False)
    # a buyback's record date (buybacks table, matched to its corporate action): shares bought after it do not take part
    # (audit 19 Nov 2026: "FDC buyback ₹500 vs ₹373.90 (+33.7%)" read as a gain open to anyone)
    bb = store.table('buybacks')
    rec = {}
    if bb is not None and not bb.empty and {'symbol', 'record_date'} <= set(bb.columns):
        for b in bb.dropna(subset=['record_date']).to_dict('records'):
            rec.setdefault(str(b['symbol']).upper(), []).append(pd.Timestamp(b['record_date']))
    rows = []
    for r in t.to_dict('records') if not t.empty else []:
        p = px.get(r.get('isin')) or {}
        close = p.get('latest_close')
        offer = r.get('offer_price')
        floor_only = False
        if r.get('offer_type') == 'delisting':   # reverse book building: the filed price is the floor until a price is accepted
            if kit._finite(r.get('accepted_price')) is not None:
                offer = r.get('accepted_price')
            else:
                floor_only = True
        rd = None
        if r.get('offer_type') == 'buyback' and pd.notna(r['_open']):
            cands = [d for d in rec.get(str(r.get('symbol') or '').upper(), []) if d <= r['_open'] and (r['_open'] - d).days <= 60]
            rd = max(cands) if cands else None
        offer_now = _today(ctx, r, offer, r['_open'])
        spread = (offer_now / close - 1) * 100 if kit._finite(offer_now) is not None and kit._finite(close) else None
        times = r.get('times_tendered')
        acc = min(1.0, 1 / times) * 100 if kit._finite(times) and times > 0 and r.get('offer_type') != 'delisting' else None
        left = _days_left(r['_close'], ref)
        live = r.get('status') == 'active' and left is not None and left >= 0
        rows.append({
            'co': _company(names.get(r.get('isin')) or r.get('company_display') or r.get('company'), str(r.get('symbol') or '').upper()),
            'type': _chip(str(r.get('offer_type') or '').capitalize(), {'buyback': 'up', 'takeover': '', 'delisting': 'wn'}.get(r.get('offer_type'), '')),
            'price': _num(offer, '₹{:,.2f}') + (' <span class="mute" title="reverse book building: the floor, not the price paid">floor</span>' if floor_only else ''),
            'rec': (esc(kit.day(rd, with_year=False)) + (' ' + _chip('passed', 'wn') if rd < ref else '')) if rd is not None else '<span class="mute">–</span>',
            'close': _num(close, '₹{:,.2f}'),
            'spread': (f'<b class="{"up" if spread > 0 else "dn"}">{spread:+.1f}%</b>' if spread is not None else '<span class="mute">–</span>'),
            'size': esc(kit.shares(r.get('shares_sought'))) if kit._finite(r.get('shares_sought')) is not None else '–',
            'times': _num(times, '{:.2f}×'),
            'acc': (_num(acc, '{:.0f}%') + ('' if not live else ' <span class="mute">so far</span>')) if acc is not None else '<span class="mute">–</span>',
            'win': esc(f'{kit.day(r["_open"], with_year=False)} – {kit.day(r["_close"], with_year=False)}') if pd.notna(r['_open']) else '–',
            'left': _chip(f'{left} days left', 'up') if live else _chip('Closed', ''),
        })
    st.html(f'<h2 class="dt-h2">Tender offers <span>buybacks, open offers, delistings · open now, or closing {rng}</span></h2>')
    st.html(_table([('co', 'Company', 'l'), ('type', 'Type', 'l'), ('price', 'Offer', 'r'), ('rec', 'Record date', 'r'),
                    ('close', 'Last close', 'r'), ('spread', 'Spread', 'r'), ('size', 'Shares sought', 'r'), ('times', 'Tendered', 'r'),
                    ('acc', 'Acceptance', 'r'), ('win', 'Window', 'r'), ('left', 'Status', 'l')], rows)
            if rows else f'<p class="dt-empty">No tender offers open or closing {rng} (NSE tender list).{_unconfirmed("tenders")}</p>')
    if rows:
        v4.foot('<p class="dt-foot">A buyback takes shares held on its record date: once the date has passed, shares bought now do not '
                'take part, and the spread is not open to a new buyer. A delisting shows its floor until a price is accepted.</p>')

    # Rights issues (listing stage, allotted in the range): shares_listed is the pre-issue base (ratio checks: Ola 2:25, Century 3:8)
    rrows = []
    if not rt.empty:
        rt = rt[(rt['stage'] == 'listing')].assign(_a=pd.to_datetime(rt['allotment_date'], errors='coerce'))
        rt = rt[rg.mask(rt['_a'])].sort_values('_a', ascending=False)
        for r in rt.to_dict('records'):
            p = px.get(r.get('isin')) or {}
            close, offer = p.get('latest_close'), r.get('offer_price')
            offer_now = _today(ctx, r, offer, r['_a'])
            disc = (offer_now / close - 1) * 100 if kit._finite(offer_now) is not None and kit._finite(close) else None
            base, new = r.get('shares_listed'), r.get('shares_allotted')
            dil, est = None, False
            try:
                a, b = (float(x) for x in str(r.get('ratio') or '').split(':'))
            except ValueError:
                a = b = None
            if a and b and kit._finite(base) and kit._finite(new) and base > 0 and abs(new / base - a / b) <= 0.02 * a / b:
                dil = new / (base + new) * 100      # the filed base reconciles with the ratio
            elif a and b:
                dil, est = a / (a + b) * 100, True  # entitlement if fully taken up (the filed base does not reconcile)
            rrows.append({'co': _company(names.get(r['isin']) or r['company'], r.get('symbol')), 'ratio': esc(str(r.get('ratio') or '–')),
                          'price': _num(offer, '₹{:,.2f}'), 'close': _num(close, '₹{:,.2f}'),
                          'disc': _num(disc, '{:+.1f}%'), 'dil': _num(dil, '{:.1f}%') + (' <span class="mute" title="from the ratio, if fully taken up">ratio</span>' if est else ''),
                          'amt': esc(kit.rupees(r.get('amount_raised'))) if kit._finite(r.get('amount_raised')) is not None else '–',
                          'rec': esc(kit.day(r.get('record_date'), with_year=False)) if r.get('record_date') else '–',
                          'allot': esc(kit.day(r['_a'], with_year=False))})
    st.html(f'<h2 class="dt-h2">Rights issues <span>allotted {rng}</span></h2>')
    st.html(_table([('co', 'Company', 'l'), ('ratio', 'Ratio', 'r'), ('price', 'Issue price', 'r'), ('close', 'Last close', 'r'),
                    ('disc', 'vs close', 'r'), ('dil', 'Dilution', 'r'), ('amt', 'Raised', 'r'), ('rec', 'Record date', 'r'),
                    ('allot', 'Allotted', 'r')], rrows) if rrows else f'<p class="dt-empty">No rights issues allotted {rng}.</p>')

    # QIPs (listing stage, allotted in the range): issue price against the SEBI floor
    qrows = []
    if not q.empty:
        q = q[q['stage'] == 'listing'].assign(_a=pd.to_datetime(q['allotment_date'], errors='coerce'))
        q = q[rg.mask(q['_a'])].sort_values('_a', ascending=False)
        for r in q.to_dict('records'):
            p = px.get(r.get('isin')) or {}
            close = p.get('latest_close')
            paid = _today(ctx, r, r.get('issue_price'), r['_a'])
            since = (close / paid - 1) * 100 if kit._finite(close) and kit._finite(paid) else None
            qrows.append({'co': _company(names.get(r['isin']) or r['company'], r.get('symbol')),
                          'floor': _num(r.get('floor_price'), '₹{:,.2f}'), 'price': _num(r.get('issue_price'), '₹{:,.2f}'),
                          'vs': _num(r.get('issue_vs_floor'), '{:+.2f}%'), 'close': _num(close, '₹{:,.2f}'),
                          'since': (f'<span class="{"up" if since > 0 else "dn"}">{since:+.1f}%</span>' if since is not None else '–'),
                          'amt': esc(kit.rupees(r.get('amount_raised'))) if kit._finite(r.get('amount_raised')) is not None else '–',
                          'n': _num(r.get('allottees'), '{:,.0f}'), 'allot': esc(kit.day(r['_a'], with_year=False))})
    st.html(f'<h2 class="dt-h2">QIPs <span>allotted {rng} · issue price against the SEBI floor</span></h2>')
    st.html(_table([('co', 'Company', 'l'), ('floor', 'SEBI floor', 'r'), ('price', 'Issue price', 'r'), ('vs', 'vs floor', 'r'),
                    ('close', 'Last close', 'r'), ('since', 'Since issue', 'r'), ('amt', 'Raised', 'r'), ('n', 'Allottees', 'r'),
                    ('allot', 'Allotted', 'r')], qrows) if qrows else f'<p class="dt-empty">No QIPs allotted {rng}.</p>')

    # Preferential (listing stage, allotted in the range): price against the ICDR minimum where it is filed or computed
    prows = []
    if not pf.empty:
        pf = pf[pf['stage'] == 'listing'].assign(_a=pd.to_datetime(pf['allotment_date'], errors='coerce'))
        pf = pf[rg.mask(pf['_a'])].sort_values('_a', ascending=False)
        for r in pf.to_dict('records'):
            p = px.get(r.get('isin')) or {}
            close = p.get('latest_close')
            price = r.get('offer_price')
            paid = _today(ctx, r, price, r['_a'])
            since = (close / paid - 1) * 100 if kit._finite(close) and kit._finite(paid) and paid > 0 else None
            prows.append({'co': _company(names.get(r['isin']) or r['company'], r.get('symbol')),
                          'to': esc({'PROMOTER': 'Promoters', 'NON_PROMOTER': 'Non-promoters', 'MIXED': 'Both'}.get(r.get('allottee_category'), '–')),
                          'price': _num(price, '₹{:,.2f}'), 'vs': _num(r.get('vs_icdr_min'), '{:+.1f}%'),
                          'close': _num(close, '₹{:,.2f}'),
                          'since': (f'<span class="{"up" if since > 0 else "dn"}">{since:+.1f}%</span>' if since is not None else '–'),
                          'amt': esc(kit.rupees(r.get('amount_raised'))) if kit._finite(r.get('amount_raised')) is not None else '–',
                          'allot': esc(kit.day(r['_a'], with_year=False))})
    st.html(f'<h2 class="dt-h2">Preferential allotments <span>allotted {rng} · price against the SEBI (ICDR) minimum where known</span></h2>')
    st.html(_table([('co', 'Company', 'l'), ('to', 'Allotted to', 'l'), ('price', 'Issue price', 'r'), ('vs', 'vs ICDR min', 'r'),
                    ('close', 'Last close', 'r'), ('since', 'Since issue', 'r'), ('amt', 'Raised', 'r'), ('allot', 'Allotted', 'r')],
                   prows[:40]) if prows else f'<p class="dt-empty">No preferential allotments listed {rng}.</p>')
    if len(prows) > 40:
        v4.foot(f'<p class="dt-foot">{len(prows) - 40} more preferential allotments in the period.</p>')


# ---- Deals: matched pairs as one line ---------------------------------------------------------------------------------

def _deal_rows(d):
    """Deal rows (matched pairs as one line), the market-maker legs and the legs under ₹1 Cr clubbed."""
    mm = d['client_is_market_maker'].astype('boolean').fillna(False) if 'client_is_market_maker' in d else pd.Series(False, index=d.index)
    churn, d = int(mm.sum()), d[~mm]
    rows, used = [], set()
    if 'matched_pair' in d and d['matched_pair'].notna().any():
        for pid, g in d[d['matched_pair'].notna()].groupby('matched_pair'):
            if len(g) != 2 or set(g['side']) != {'BUY', 'SELL'}:
                continue
            b, s_ = g[g['side'] == 'BUY'].iloc[0], g[g['side'] == 'SELL'].iloc[0]
            used.update(g.index)
            grp = (bool(b.get('client_is_promoter')) and bool(s_.get('client_is_promoter'))) or bool(b.get('same_group') is True or str(b.get('same_group')) == 'True')
            rows.append(dict(_v=b['value'], date=b['date'], isin=b['isin'], company=b['company'], sym=b.get('nse_symbol') or b.get('symbol'),
                             kind=_chip('Group transfer', '') if grp else _chip('Negotiated cross', 'wn'),
                             who=f'{esc(str(s_["client_name"]))} <span class="mute">→</span> {esc(str(b["client_name"]))}',
                             qty=b['quantity'], price=b['price'], pct=b.get('pct_of_mcap'), feed=b.get('feeds'), ex=b.get('exchange'), n=b.get('trades')))
    rest = d.drop(index=list(used))
    small = rest['value'] < 1e7
    clubbed_small, rest = int(small.sum()), rest[~small]
    for r in rest.to_dict('records'):
        buy = r['side'] == 'BUY'
        cp = str(r.get('counterparties') or '').split('; ')[0]
        # a client that bought and sold the same day is netted in the clean layer (deals._net_two_way_days): said
        gb, gs = kit._finite(r.get('two_way_bought')), kit._finite(r.get('two_way_sold'))
        net = (f' <span class="mute" title="the same client bought and sold this day; the line is the difference">· net of '
               f'{esc(kit.shares(gb))} bought, {esc(kit.shares(gs))} sold</span>') if gb is not None and gs is not None else ''
        rows.append(dict(_v=r['value'], date=r['date'], isin=r['isin'], company=r['company'], sym=r.get('nse_symbol') or r.get('symbol'),
                         side=r['side'], client=str(r['client_name']), promoter=bool(r.get('client_is_promoter')),
                         kind=_chip('Buy' if buy else 'Sell', 'up' if buy else 'dn') + (' ' + _chip('Promoter', '') if r.get('client_is_promoter') else ''),
                         who=esc(str(r['client_name'])) + net + (f' <span class="mute">· other side: {esc(cp)}</span>' if cp else ''),
                         qty=r['quantity'], price=r['price'], pct=r.get('pct_of_mcap'), feed=r.get('feeds'), ex=r.get('exchange'), n=r.get('trades')))
    return rows, churn, clubbed_small


BLOCK_MIN_LEGS = 3   # three or more clients on one side of one stock, one day and one price: one block, one line


def club_blocks(rows: list[dict]) -> list[dict]:
    """Many clients on one side of one stock at one price on one day are one block (audit 19 Nov 2026: IIFL Finance's
    buyers at ₹617 took about 20 of the 80 rows): one line naming the largest three and counting the rest."""
    groups: dict = {}
    for i, r in enumerate(rows):
        if r.get('side') and kit._finite(r.get('price')) is not None:
            groups.setdefault((r['isin'], pd.Timestamp(r['date']).normalize(), r['side'], round(float(r['price']), 1)), []).append(i)
    drop, out = set(), []
    for (isin, day, side, price), idx in groups.items():
        if len(idx) < BLOCK_MIN_LEGS:
            continue
        g = sorted((rows[i] for i in idx), key=lambda x: -(x['_v'] or 0))
        drop.update(idx)
        names_ = ', '.join(esc(x['client']) for x in g[:3]) + (f' <span class="mute">+{len(g) - 3} more</span>' if len(g) > 3 else '')
        first = g[0]
        out.append(dict(first, _v=sum(x['_v'] or 0 for x in g), qty=sum(kit._finite(x['qty']) or 0 for x in g),
                        pct=sum(kit._finite(x['pct']) or 0 for x in g) or None, n=sum(kit._finite(x.get('n')) or 1 for x in g),
                        kind=_chip(f'{len(g)} {"buyers" if side == "BUY" else "sellers"}', 'up' if side == 'BUY' else 'dn'),
                        who=names_, client=g[0]['client']))
    return [r for i, r in enumerate(rows) if i not in drop] + out


def _deal_table(rows, names, limit=80, company_col=True, with_year=False, now: dict | None = None) -> str:
    now = now or {}
    out = [{'date': esc(kit.day(r['date'], with_year=with_year)), 'co': _company(names.get(r['isin']) or r['company'], r['sym']),
            'kind': r['kind'], 'who': f'<span class="clip">{r["who"]}</span>', 'qty': esc(kit.shares(r['qty'])), 'price': _num(r['price'], '₹{:,.2f}'),
            'now': _num(kit._finite((now.get(r['isin']) or {}).get('latest_close')), '₹{:,.2f}'),
            'val': esc(kit.rupees(r['_v'])), 'pct': _num(r['pct'], '{:.2f}%'),
            # one line per client, day and side: the exchange rows it adds up are counted (C6: others list 2-4 rows a deal)
            'src': esc(f'{str(r.get("ex") or "").upper()} {r.get("feed") or ""}'.strip())
                   + (f' <span class="mute" title="exchange rows added into this line">· {int(r["n"])} rows</span>'
                      if kit._finite(r.get('n')) is not None and r['n'] > 1 else '')} for r in rows[:limit]]
    cols = [('date', 'Date', 'l ph'), ('co', 'Company', 'l'), ('kind', 'Type', 'l'), ('val', '₹ value', 'r'),
            ('pct', '% of co.', 'r'), ('qty', 'Shares', 'r ph'), ('price', 'Price', 'r ph'), *([('now', 'Now', 'r')] if now else []), ('who', 'Client', 'l ph'), ('src', 'Source', 'l ph')]
    if not company_col:
        cols = [c for c in cols if c[0] != 'co']
    return _table(cols, out) if out else '<p class="dt-empty">No deals of ₹1 Cr or more in the period.</p>'


def _deal_glance(d, r: dates.Range, names) -> None:
    """Bought or sold at a glance (owner, 19 Nov 2026): who bought and who sold, by buyer group, and the net rupees per
    company, over the page's range. Market makers left out; every size counts."""
    groups = page_charts.deals_by_buyer_group(d)
    split = charts.split_rows(list(zip(groups['group'], groups['buy'], groups['sell'])),
                              note=lambda b, s: f'net {kit.rupees(b - s, signed=True)}') if len(groups) else ''
    net = page_charts.deals_net_by_company(d, names)
    bars = charts.diverging_bar(net, 'company', 'net', fmt=lambda v: kit.rupees(v, signed=True), tag='tag', limit=15)
    if not (split or bars):
        return
    out = [f'<div class="cg-glance"><h2 class="dt-h2">Who bought, who sold? <span>bulk and block deals · {esc(dates.describe(r))} · '
           'market makers left out</span></h2>']
    if split:
        out.append(charts.buy_sell_split(groups['buy'].sum(), groups['sell'].sum()) + '<h3>By buyer type <span>bar length: '
                   'the group\'s rupees against the largest group\'s</span></h3>' + split
                   + '<p class="chart-cap">The type is read from the client\'s name (mutual fund, insurer, foreign investor); a client the '
                   'exchange marks as the company\'s promoter is a promoter. Others: banks, pension funds, AIFs, companies, individuals and '
                   'names with no clear type. Deals under ₹1 Cr are counted here, though clubbed in the list.</p>')
    if bars:
        n = len(net[net['net'].ne(0)])
        out.append('<h3>Net bought or sold, by company <span>bought less sold in the deals'
                   + (f' · the 15 largest of {n}' if n > 15 else '') + '</span></h3>' + bars
                   + '<p class="chart-cap">Only the clients the exchange names are in a deal list, so a block sold to many small buyers '
                   'reads as net selling, and a block whose buyers are all named nets out (the largest blocks are in the answers '
                   'above and the list below).</p>')
    st.html(''.join(out) + '</div>')


def deals():
    ctx = load()
    if not need_data(ctx):
        return
    r = _range(ctx, 'deals', ctx.deals['date'] if not ctx.deals.empty else None)
    _, _, names = moves.lookups(ctx)
    d = ctx.deals
    d = d[r.mask(d['date'])] if not d.empty else d
    rows, churn, clubbed_small = _deal_rows(d)
    rows = club_blocks(rows)
    rows.sort(key=lambda x: -(x['_v'] or 0))
    _strip(ctx, [f'bulk and block deals {esc(dates.label(r))}', 'NSE and BSE', 'market makers clubbed'])
    st.html(v4.head_html('', f'Bulk and block deals · {esc(dates.describe(r))}') + v4.tiles_html([
        ('Deals', str(len(rows)), f'₹1 Cr and over{", 80 drawn" if len(rows) > 80 else ""}'),
        ('Market makers', str(churn), 'legs clubbed'), ('Small', str(clubbed_small), 'legs under ₹1 Cr')]))
    sells = [r for r in rows if r.get('side') == 'SELL']
    prom = [r for r in rows if r.get('side') == 'SELL' and r.get('promoter')]
    if sells:
        t = sells[0]
        _qa('Who sold the biggest blocks?', f'{esc(t["client"])} in {esc(str(names.get(t["isin"]) or t["company"]))}, {esc(kit.rupees(t["_v"]))}',
            ', '.join(f'{x["client"]} in {names.get(x["isin"]) or x["company"]} ({kit.rupees(x["_v"])})' for x in sells[1:4]) + '.' if len(sells) > 1 else '')
    _qa('Are promoters selling through deals?', (f'Yes: {_names_list([str(names.get(x["isin"]) or x["company"]) for x in prom], 3)}'
                                                 if prom else 'No promoter sale in a bulk or block deal'),
        f'{len(prom)} promoter {"sale" if len(prom) == 1 else "sales"} in deals, {kit.rupees(sum(x["_v"] or 0 for x in prom))} in all.' if prom else '')
    _deal_glance(d, r, names)
    st.html('<h2 class="dt-h2">Every deal <span>largest first · a block bought or sold by three or more clients at one price is one line</span></h2>')
    st.html(_deal_table(rows, names, now=moves.lookups(ctx)[0]))
    note = '' if 'matched_pair' in ctx.deals else ' Matched pairs show as one line once the nightly clean has run with the new rule.'
    v4.foot(f'<p class="dt-foot">A group transfer is a matched buyer and seller who are both the company\'s promoters, or two arms of one group; '
            f'a negotiated cross is a matched pair that is not. {len(rows) - 80 if len(rows) > 80 else 0} more deals not shown.{note}</p>')


# ---- Stakes: SAST crossings and pledges ---------------------------------------------------------------------------------

THRESHOLDS = (5, 10, 15, 20, 25, 50, 75)
SAST_COLS = [('co', 'Company', 'l'), ('who', 'Holder', 'l ph'), ('act', '', 'l'), ('moved', 'Moved', 'r'), ('stake', 'Stake', 'r'),
             ('cross', 'Threshold', 'l ph'), ('mode', 'Mode · Reg', 'l ph'), ('when', 'Trade', 'r ph'), ('filed', 'Filed', 'r ph'), ('ev', 'Evidence', 'l ph')]


# insiders_clean/sast.py reasons, as the row's tooltip on Stakes
HELD_BACK_WHY = {'no_shares_moved': 'The filing names this holder but no shares moved',
                 'figures_disagree': 'The shares, the percentage and the stake after do not agree with each other in the filing',
                 'filed_by_law_firm': 'Filed in the name of a law firm, which holds nothing: held back until the filing is read',
                 'promoter_whole_stake_out_mode_others': 'A promoter\'s whole stake of 70% or more to 0% with mode "Others": '
                                                         'held back until the filing is read'}


def _crossed(before, after) -> str:
    if not (kit._finite(before) is not None and kit._finite(after) is not None):
        return ''
    lo, hi = sorted((before, after))
    hit = [t for t in THRESHOLDS if lo < t <= hi]
    if not hit:
        return ''
    span = f'{hit[0]}%' if len(hit) == 1 else f'{hit[0]}–{hit[-1]}%'   # a range keeps the column narrow (5–20%, not 5%, 10%, 15%, 20%)
    return ('crossed ' if after > before else 'fell below ') + span


def sast_action(moved, action_type, mode) -> tuple[str, str]:
    """(label, tone) of a SAST row: by the filed move when there is one, else by the filed action type; a preferential
    or other allotment with no move filed is 'Allotted' (audit 19 Nov 2026: Granules and Vaswani preferential rows read
    'Sold' because a blank move counted as not-up)."""
    m = kit._finite(moved)
    if m is not None and m != 0:
        return ('Bought', 'up') if m > 0 else ('Sold', 'dn')
    a, md = str(action_type or '').lower(), str(mode or '').lower()
    if 'allot' in md or 'preferential' in md or 'public issue' in md:
        return 'Allotted', ''
    if a.startswith('acqui'):
        return 'Bought', 'up'
    if a.startswith('sale') or a.startswith('sold'):
        return 'Sold', 'dn'
    return 'Filed', ''


def _sast_rows(sa, names, with_year=False):
    """SAST Reg 29 rows, newest first; inter-se transfers and moves under 0.1% counted, not listed. `sa` has _f (filed)."""
    rows = []
    inter_m = sa['mode'].astype(str).str.lower().str.contains('inter')
    tiny_m = pd.to_numeric(sa['percent_equity_traded'], errors='coerce').abs() < 0.1
    inter, tiny = int(inter_m.sum()), int((tiny_m & ~inter_m).sum())
    for r in sa[~inter_m & ~tiny_m].sort_values('_f', ascending=False).to_dict('records'):
        moved = r.get('percent_equity_traded')
        after = r.get('post_stake_pct')
        before = after - moved if kit._finite(after) is not None and kit._finite(moved) is not None else None
        lag = (pd.Timestamp(r['_f']).normalize() - pd.to_datetime(r.get('trade_date_to'), errors='coerce')).days \
            if pd.notna(pd.to_datetime(r.get('trade_date_to'), errors='coerce')) else None
        att = r.get('attachment')
        why = r.get('held_back_reason') if isinstance(r.get('held_back_reason'), str) else None
        act = (_chip('Encumbrance', '') if why in ('lender_or_trustee', 'encumbrance_mode')   # shares held as security
               else f'<span title="{esc(HELD_BACK_WHY.get(why, why), quote=True)}">{_chip("Held back", "wn")}</span>' if why
               else _chip(*sast_action(moved, r.get('action_type'), r.get('mode'))))
        rows.append({'co': _company(names.get(r.get('isin')) or r.get('company_display') or r.get('company'), r.get('symbol')),
                     'who': '<span class="clip" style="max-width:220px">' + esc(str(r.get('acquirer_name') or '')) + '</span>' + (' ' + _chip('Promoter', '') if r.get('is_promoter') else ''),
                     'act': act,
                     'moved': _num(moved, '{:+.2f}%'), 'stake': (f'<span title="Derived: stake after less the move; NSE files the after and the move only">{_num(before, "{:.2f}%")}</span>'
                               + ' → ' + _num(after, '{:.2f}%')),
                     'cross': esc(_crossed(before, after)), 'mode': esc(str(r.get('mode') or '')) + f' <span class="mute">{esc(str(r.get("regulation") or "").replace("Reg", ""))}</span>', 'reg': '',
                     'when': esc(kit.day(r.get('trade_date_to'), with_year=with_year)) if r.get('trade_date_to') else '–',
                     'filed': esc(kit.day(r['_f'], with_year=with_year)) + (' ' + _chip(f'{lag}d late', 'wn') if lag is not None and lag > 14 else ''),
                     'ev': f'<a class="ev" href="{esc(att, quote=True)}" target="_blank">Filing</a>' if isinstance(att, str) and att.startswith('http') else ''})
    return rows, inter, tiny


def _stake_glance(sa, r: dates.Range, names) -> None:
    """Up or down at a glance (owner, 19 Nov 2026): the largest stake moves in points either way, and how many filings
    went through each threshold, up and down. The same filings as the table (inter-se, under 0.1% and held back out)."""
    mv = page_charts.stake_moves(sa, names)
    if mv.empty:
        return
    mv['tag'] = [' · '.join(x for x in (str(h)[:34], _crossed(b, a), 'promoter' if p else '') if x)
                 for h, b, a, p in zip(mv['holder'], mv['before'], mv['after'], mv['promoter'])]
    bars = charts.diverging_bar(mv, 'company', 'moved', tag='tag', limit=15)
    cnt = page_charts.crossing_counts(mv, THRESHOLDS)
    hit = cnt[(cnt['up'] + cnt['down']) > 0]
    tally = charts.split_rows([(f'{t}%', u, dn) for t, u, dn in zip(hit['threshold'], hit['up'], hit['down'])],
                              fmt=lambda v: f'{int(v):,}', what=('crossed up', 'fell below'), tight=True) if len(hit) else ''
    up, dn = int((mv['moved'] > 0).sum()), int((mv['moved'] < 0).sum())
    out = [f'<div class="cg-glance"><h2 class="dt-h2">Up or down? <span>SAST Reg 29 · {esc(dates.describe(r))}</span></h2>',
           charts.split_bar(up, dn, fmt=lambda v: f'{int(v):,} filings', what=('Raised a stake', 'Cut a stake'))]
    if bars:
        out.append('<h3>Largest stake moves <span>points of the company, bought or sold in the filing'
                   + (f' · the 15 largest of {len(mv)}' if len(mv) > 15 else '') + '</span></h3>' + bars)
    out.append('<h3>Thresholds crossed <span>filings that went through each line, up or down</span></h3>'
               + (tally + (f'<p class="chart-cap">No filing crossed {", ".join(f"{t}%" for t in cnt.loc[(cnt["up"] + cnt["down"]) == 0, "threshold"])}.</p>'
                           if len(hit) < len(cnt) else '')
                  if tally else '<p class="chart-cap">No filing in the range crossed 5, 10, 15, 20, 25, 50 or 75%.</p>'))
    out.append('<p class="chart-cap">The stake before is derived (after less the move): NSE files the stake after and the move.</p>')
    st.html(''.join(out) + '</div>')


def stakes():
    ctx = load()
    if not need_data(ctx):
        return
    en = ctx.encumbrances
    r = _range(ctx, 'stakes', ctx.sast['broadcast_ts'] if ctx.sast is not None and 'broadcast_ts' in ctx.sast else None,
               en['broadcast_date'] if en is not None and 'broadcast_date' in en else None, default='1m')
    _, _, names = moves.lookups(ctx)
    _strip(ctx, [f'SAST Reg 29 and Reg 31 filings made public {esc(dates.label(r))}', 'NSE and BSE'])
    st.html(v4.head_html('', f'Stakes and pledges · {esc(dates.describe(r))}',
                         'Holders crossing 5%, 10%, 25% or moving 2% or more, and promoter pledges netted per day.'))
    sa = ctx.sast
    rows, inter, tiny = [], 0, 0
    if sa is not None and not sa.empty:
        sa = sa.assign(_f=pd.to_datetime(sa['broadcast_ts'], errors='coerce', format='mixed'))
        sa = sa[r.mask(sa['_f'])]
        rows, inter, tiny = _sast_rows(sa, names)
    _stake_glance(sa, r, names)
    st.html('<h2 class="dt-h2">Stake changes <span>SAST Reg 29 · inter-se transfers and moves under 0.1% clubbed</span></h2>')
    st.html(_table(SAST_COLS, rows[:80]) if rows else f'<p class="dt-empty">No SAST Reg 29 filings in the period.{_unconfirmed("sast")}</p>')
    v4.foot(f'<p class="dt-foot">Clubbed: <b>{inter}</b> inter-se transfers within promoter groups, <b>{tiny}</b> moves under 0.1% of the company. '
            'Stake: the figure before the arrow is derived (after less the move); NSE files the stake after and the move.</p>')

    try:
        _pledges(ctx, r, names)
    except Exception as exc:   # say what failed instead of breaking the page; shown, not hidden
        st.html(f'<p class="dt-empty">Pledges could not be drawn: {esc(type(exc).__name__)}: {esc(str(exc)[:200])}</p>')


def _encumbered_after(g):
    """% of the company encumbered after the day's events, over the holders who filed: each holder's last
    `post_event_holding_pct`. NSE's `encumbPerc` (our `encumbered_pct`) is the encumbrance BEFORE the event: Themis
    Medicare 4.89% before + 2.71% created = 7.60% after; Paisalo 3.17 + 1.10 = 4.27 (raw sample, 13 Nov 2026)."""
    if 'post_event_holding_pct' not in g:
        return None
    v = pd.to_numeric(g['post_event_holding_pct'].astype(str).str.strip(), errors='coerce')
    who = g['promoter_id'] if 'promoter_id' in g else pd.Series(0, index=g.index)
    last = v.groupby(who.to_numpy()).last()
    return float(last.sum()) if last.notna().any() else None


def _pledges(ctx, r: dates.Range, names):
    en = ctx.encumbrances
    prow = []
    quiet = _feed_quiet(en, r)
    if en is not None and not en.empty:
        en = en.assign(_d=pd.to_datetime(en['broadcast_date'], errors='coerce'))
        en = en[r.mask(en['_d'])]
        sign = en['event_type'].map({'Creation': 1, 'Release': -1, 'Invocation': -1}).fillna(0)
        en = en.assign(_net=pd.to_numeric(en['shares'], errors='coerce') * sign)
        key = 'isin' if 'isin' in en else 'symbol'   # the site's encumbrances table has no ISIN (DATA_DICTIONARY)
        for (isin, day), g in en.groupby([key, '_d']):
            made = g.loc[g['event_type'] == 'Creation', 'shares'].sum()
            freed = g.loc[g['event_type'] != 'Creation', 'shares'].sum()
            net = made - freed
            inv = (g['event_type'] == 'Invocation').any()
            roll = made > 0 and freed > 0 and abs(net) < 0.05 * max(made, freed)
            pctc = (g['pct_of_company'] * g['event_type'].map({'Creation': 1, 'Release': -1, 'Invocation': -1}).fillna(0)).sum()
            r0 = g.iloc[0]
            att = r0.get('attachment')
            prow.append({'_k': (0 if inv else 1, -abs(pctc)), 'co': _company((names.get(isin) if key == 'isin' else None) or r0.get('company_display') or r0.get('company'), r0.get('symbol')),
                         'ev': (_chip('Invoked', 'dn') if inv else _chip('Rollover', '') if roll else _chip('Pledged more', 'wn') if net > 0 else _chip('Released', 'up')),
                         'net': esc(kit.shares(net)) if net else '0', 'pct': _num(pctc, '{:+.2f}%'),
                         'enc': _num(_encumbered_after(g), '{:.2f}%'),
                         'lender': esc(', '.join(sorted(set(str(x) for x in g['lender'].dropna())))[:60]),
                         'rows': str(len(g)), 'filed': esc(kit.day(day, with_year=False)),
                         'src': f'<a class="ev" href="{esc(att, quote=True)}" target="_blank">Filing</a>' if isinstance(att, str) and att.startswith('http') else ''})
        prow.sort(key=lambda x: x['_k'])
    st.html('<h2 class="dt-h2">Pledges <span>SAST Reg 31 · netted per company and day · invocations first</span></h2>')
    st.html(_table([('co', 'Company', 'l'), ('ev', 'What happened', 'l'), ('net', 'Net shares', 'r'), ('pct', 'Net % of co.', 'r'),
                    ('enc', 'Encumbered after', 'r'), ('lender', 'Lender', 'l'), ('rows', 'Filings', 'r'), ('filed', 'Filed', 'r'),
                    ('src', 'Evidence', 'l')], prow[:60]) if prow else
            f'<p class="dt-empty">No pledge filings in the period (NSE Reg 31 feed; filings arrive a median 8 days after the event).{_unconfirmed("encumbrances")}</p>')
    if quiet:
        st.html(f'<p class="dt-foot">{esc(quiet)}</p>')
    _bse_pledges(ctx, r, names)


QUIET_DAYS = 3   # the range runs this many days past NSE's newest Reg 31 filing: said under the table


def _feed_quiet(en, r: dates.Range) -> str:
    """'NSE's Reg 31 feed lists nothing made public after 9 Dec' when the range runs QUIET_DAYS or more past the newest
    filing in the table (17 Dec 2026: the feed repeated the same 13 filings from 9 to 16 Dec and the page said there
    were none); '' otherwise."""
    if en is None or en.empty or 'broadcast_date' not in en:
        return ''
    newest = pd.to_datetime(en['broadcast_date'], errors='coerce').max()
    if pd.isna(newest) or (pd.Timestamp(r.end) - newest.normalize()).days < QUIET_DAYS:
        return ''
    return (f'NSE\'s Reg 31 feed lists nothing made public after {kit.day(newest, with_year=False)}, though the nightly asks '
            'it every day: quiet, not confirmed as no pledges. The filings made on BSE are below.')


def _bse_pledges(ctx, r: dates.Range, names):
    """Reg 31 filings on BSE in the range (clean/current/bse_reg31, from BSE's announcements): company, day filed, BSE's
    headline and the PDF. Listed, not read: the shares, the lender and the kind of encumbrance are in each PDF (rule 8);
    a company and day also in NSE's feed is marked so."""
    b = store.table('bse_reg31')
    if b.empty or 'broadcast_date' not in b:
        return
    b = b.assign(_d=pd.to_datetime(b['broadcast_date'], errors='coerce'))
    b = b[r.mask(b['_d'])].sort_values('_d', ascending=False, kind='stable')
    en = ctx.encumbrances
    on_nse = set()
    if en is not None and not en.empty and {'symbol', 'broadcast_date'} <= set(en.columns):
        on_nse = set(zip(en['symbol'].astype(str).str.upper(), pd.to_datetime(en['broadcast_date'], errors='coerce').dt.normalize()))
    rows = []
    for x in b.to_dict('records'):
        sym = str(x.get('nse_symbol') or '').upper()
        both = bool(sym) and (sym, x['_d'].normalize()) in on_nse
        url = x.get('file_url')
        text = str(x.get('headline') or x.get('subject') or '').strip()
        rows.append({'co': _company(names.get(x.get('isin')) or x.get('company'), x.get('nse_symbol')),
                     'what': esc(text[:110] + ('…' if len(text) > 110 else '')) + (' ' + _chip('also in NSE\'s feed', '') if both else ''),
                     'filed': esc(kit.day(x['_d'], with_year=False)),
                     'src': f'<a class="ev" href="{esc(url, quote=True)}" target="_blank">PDF</a>' if isinstance(url, str) and url.startswith('http') else ''})
    st.html(f'<h2 class="dt-h2">Pledge filings on BSE <span>SAST Reg 31 · {len(rows)} in the period · listed, not read: the shares, '
            'the lender and the kind of encumbrance are in each PDF</span></h2>')
    st.html(_table([('co', 'Company', 'l'), ('what', 'BSE headline', 'l'), ('filed', 'Filed', 'r'), ('src', 'Evidence', 'l')], rows[:60])
            if rows else '<p class="dt-empty">No Reg 31 filing on BSE in the period.</p>')
    if len(rows) > 60:
        v4.foot(f'<p class="dt-foot">The latest 60 of {len(rows)} shown.</p>')


# ---- Data health: can I trust today's numbers? -------------------------------------------------------------------------

SOURCES = [   # (label, clean table, date column, what the date is)
    ('Insider trades (SEBI PIT, NSE + BSE)', 'insider_trades', 'broadcast_date', 'filed'),
    ('Bulk and block deals (NSE + BSE)', 'deals', 'date', 'deal day'),
    ('Stake changes (SAST Reg 29)', 'sast', 'broadcast_ts', 'filed'),
    ('Pledges (SAST Reg 31, NSE)', 'encumbrances', 'broadcast_date', 'filed'),
    ('Shareholding patterns', 'shareholding', 'quarter_end', 'quarter or event'),
    ('Results (integrated filing XBRL)', 'results', ('broadcast_date', 'broadcast_at'), 'filed'),
    ('Tender offers (buyback, open offer, delisting)', 'tenders', 'last_seen', 'last listed'),
    ('Preferential issues', 'preferential', 'posted_on', 'posted'),
    ('Rights issues', 'rights', 'posted_on', 'posted'),
    ('QIPs', 'qip', 'posted_on', 'posted'),
    ('Board meetings', 'meetings', 'intimation_ts', 'intimated'),
    ('Corporate actions', 'actions', None, ''),
]
KNOWN = {   # what the raw data showed on 12 Nov 2026 (docs/TODO.md, the design synthesis)
    'encumbrances': 'NSE posts Reg 31 pledges a median 8 days (up to 56) after the event: the last week is always thin.',
    'sast': 'BSE\'s SAST feed returned no rows for 6-12 Nov while NSE had 30: BSE rows are unconfirmed until it answers again.',
    'results': 'Year-ago quarters loaded back to Apr 2025 filings (93% of Sep 2026 companies).',
}


def data_health():
    ctx = load()
    if not need_data(ctx):
        return
    ref = pd.Timestamp(ctx.ref)
    rep = store.report() or {}
    tabs = rep.get('tables', {})
    _strip(ctx, [f'cleaning run of {kit.day(rep.get("run_date"))}' if rep.get('run_date') else 'no cleaning report'])
    st.html(v4.head_html('', 'Data health', 'Rows held, latest date and what cleaning removed, per source. Amber: over 3 days old. Red: over 10.'))
    rows = []
    for label, name, col, what in SOURCES:
        try:
            t = store.table(name)
        except Exception:   # a table not published yet: say so, don't fail the page
            t = pd.DataFrame()
        last = None
        cols = [c for c in ((col,) if isinstance(col, str) else (col or ())) if not t.empty and c in t]
        if cols:
            v = pd.to_datetime(t[cols[0]], errors='coerce', format='mixed', utc=cols[0].endswith('_at'))
            last = (v.dt.tz_convert('Asia/Kolkata').dt.tz_localize(None) if cols[0].endswith('_at') else v).max()
        age = max(0, (ref.normalize() - last.normalize()).days) if last is not None and pd.notna(last) and what != 'quarter or event' else None
        tone = '' if age is None else ('up' if age <= 3 else 'wn' if age <= 10 else 'dn')
        tr = tabs.get(name, {})
        removed = sum(v.get('count', 0) for v in tr.get('removed', {}).values()) if isinstance(tr.get('removed'), dict) else None
        flagged = sum(tr.get('flagged', {}).values()) if isinstance(tr.get('flagged'), dict) else None
        rows.append({'src': esc(label), 'rows': f'{len(t):,}' if not t.empty else '<span class="mute">none</span>',
                     'last': (esc(kit.day(last)) + (f' <span class="mute">({what})</span>' if what else '')) if last is not None and pd.notna(last) else '<span class="mute">–</span>',
                     'age': _chip(f'{age} days old' if age else 'current', tone) if age is not None else '<span class="mute">–</span>',
                     'rem': f'{removed:,}' if removed else '<span class="mute">–</span>',
                     'flag': f'{flagged:,}' if flagged else '<span class="mute">–</span>',
                     'note': f'<span class="wrap">{esc(KNOWN.get(name, ""))}</span>'})
    st.html(_table([('src', 'Source', 'l'), ('rows', 'Rows', 'r'), ('last', 'Latest', 'r'), ('age', 'Age', 'l'),
                    ('rem', 'Removed', 'r'), ('flag', 'Held back', 'r'), ('note', 'Known limits', 'l')], rows))
    v4.foot('<p class="dt-foot">Removed: exact copies, revisions replaced and rows outside the product window, each counted by reason. '
            'Held back: kept but out of rankings until checked. Raw exchange responses are kept byte for byte under raw_v2/.</p>')
    _events_run(store.events_report())


def _events_run(ev: dict) -> None:
    """The last nightly NSE events run: rows fetched per stream, NSE's own results count against what we listed, and
    the night's notes (a short listing, a refusal), as the collector wrote them (run_daily.publish_report)."""
    st.html('<h2 class="dt-h2">Last NSE events run <span>as the collector reported it</span></h2>')
    if not ev:
        st.html('<p class="dt-empty">Not published yet: the nightly run writes its report from 13 Nov 2026.</p>')
        return
    rows = []
    for name, e in (ev.get('streams') or {}).items():
        if not isinstance(e, dict):
            continue
        listed = ''
        if name == 'results' and ev.get('results_total'):
            got, tot = int(ev.get('results_listed') or 0), int(ev['results_total'])
            listed = _chip(f'{got:,} of {tot:,} NSE lists', 'up' if got >= tot else 'dn')
        rows.append({'s': esc(name), 'f': _num(e.get('fetched'), '{:,.0f}'), 'c': _num(e.get('clean_rows'), '{:,.0f}'), 'x': listed})
    w = ev.get('window') or ['', '']
    v4.foot(f'<p class="dt-foot">Run of {esc(str(ev.get("run_date") or "?"))}, window {esc(str(w[0]))} to {esc(str(w[-1]))}.</p>')
    st.html(_table([('s', 'Stream', 'l'), ('f', 'Fetched', 'r'), ('c', 'Rows kept', 'r'), ('x', 'Against the exchange', 'l')], rows)
            if rows else '<p class="dt-empty">The report has no streams.</p>')
    notes = [str(n) for n in ev.get('notes') or []]
    v4.foot('<p class="dt-foot">' + ('<b>Notes:</b> ' + ' · '.join(esc(n) for n in notes[:12]) if notes else 'No failures or short listings noted.') + '</p>')


# ---- Results: one financial-year quarter, filtered by size and industry (screens/results.py, 19 Nov 2026) ----------

def results():
    from screens import results as results_page
    results_page.render()


# ---- Calendar: what is coming, day by day ------------------------------------------------------------------------------

def _words(text, n: int = 160) -> str:
    """Text cut at a word, with an ellipsis (audit 19 Nov 2026: details cut mid-word, "Debe", "of t")."""
    t = str(text or '').strip()
    return t if len(t) <= n else t[:n].rsplit(' ', 1)[0].rstrip(',;:') + ' …'


def calendar():
    from screens import filings_all
    ctx = load()
    if not need_data(ctx):
        return
    ref = looking_from(ctx)   # not the last filing's day: Friday was called "today" on a Monday
    _, up = filings_all._upcoming(ctx, ref, filings_all._names(ctx))
    a = ctx.actions
    # a forward range (owner, 19 Nov 2026): from the data's date to the furthest date the filings name
    rg = dates.range_picker('calendar', *dates.bounds(up['made_public'] if up is not None and not up.empty else None,
                                                     a['ex_date'] if a is not None and not a.empty and 'ex_date' in a else None,
                                                     hi=ref, forward=True), default='1m', forward=True)
    _strip(ctx, [f'showing {esc(dates.label(rg, forward=True))}', 'board meetings on fund raising or buybacks', 'tender windows closing',
                 'lock-ins ending', 'record dates'])
    st.html(v4.head_html('', f'Calendar · {esc(dates.describe(rg))}',
                         'What can move a stock next: fund-raising and buyback meetings, offers closing, lock-ins ending, record dates.'))
    rows = []
    small_locks = 0
    if up is not None and not up.empty:
        up = up.assign(_d=pd.to_datetime(up['made_public'], errors='coerce').dt.normalize())
        up = up[rg.mask(up['_d'])]
        lock = up['what'].astype(str).str.lower().str.contains('lock-in')
        for (d, sym, co), g in up[lock].groupby(['_d', 'nse_symbol', 'company'], dropna=False):
            n, val = len(g), pd.to_numeric(g['value'], errors='coerce').sum()
            if not val >= 1e7:   # audit 19 Nov 2026: "Sepc · 0 shares", ₹12.76 L lock-ins; under ₹1 Cr of supply is counted, not listed
                small_locks += 1
                continue
            rows.append({'_d': d, 'co': _company(co, sym), 'what': 'Lock-in ends',
                         'detail': f'<span class="wrap">{n} allotment{"s" if n > 1 else ""} free to trade</span>' if n > 1 else
                                   f'<span class="wrap">{esc(_words(g["what_sub"].iloc[0]))}</span>',
                         'size': esc(kit.rupees(val)) if val > 0 else ''})
        for r in up[~lock].to_dict('records'):
            rows.append({'_d': r['_d'], 'co': _company(r.get('company'), r.get('nse_symbol')), 'what': esc(str(r.get('what') or '')),
                         'detail': f'<span class="wrap">{esc(_words(r.get("what_sub")))}</span>',
                         'size': esc(kit.rupees(r['value'])) if kit._finite(r.get('value')) is not None else ''})
    if a is not None and not a.empty and 'ex_date' in a:
        a = a.assign(_d=pd.to_datetime(a['ex_date'], errors='coerce').dt.normalize())
        keep = a['purpose'].astype(str).str.lower().isin(['buyback', 'bonus', 'split', 'rights', 'consolidation'])
        for r in a[keep & rg.mask(a['_d'])].to_dict('records'):
            rows.append({'_d': r['_d'], 'co': _company(r.get('company'), r.get('symbol')),
                         'what': esc(f'Ex-date: {str(r.get("purpose") or "").capitalize()}'),
                         'detail': f'<span class="wrap">{esc(str(r.get("subject") or "")[:120])}</span>', 'size': ''})
    rows.sort(key=lambda x: x['_d'])
    out = [dict(r, day=esc(pd.Timestamp(r['_d']).strftime('%a %d %b')),
                away=_chip('today', 'wn') if r['_d'] == ref else esc('tomorrow' if (r['_d'] - ref).days == 1 else f'in {(r["_d"] - ref).days} days')) for r in rows]
    st.html(_table([('day', 'Date', 'l'), ('away', '', 'l'), ('co', 'Company', 'l'), ('what', 'Event', 'l'),
                    ('detail', 'Detail', 'l'), ('size', 'Size', 'r')], out[:150]) if out else
            f'<p class="dt-empty">Nothing on the calendar, {esc(dates.describe(rg))}.</p>')
    v4.foot('<p class="dt-foot">An ex-date is the first day a buyer no longer gets the benefit: buy before it. Dividends are left out.'
            + (f' {small_locks} lock-ins of under ₹1 Cr each counted, not listed.' if small_locks else '') + '</p>')


# ---- Company: the same dense tables, one company, 12 months (R8) ------------------------------------------------------

def company_tables(ctx, isin: str | None, sym: str, days: int = 365, rng: dates.Range | None = None,
                   bars: dict | None = None, government: str = '') -> None:
    """Insider decisions, deals and SAST stake changes of one company, as on the topic pages, over `rng` (the company
    page's date control) or the `days` days to the as-of date. Every decision is listed (no size bar: on its own page a
    company's small decisions are the story); market makers, inter-se transfers and moves under 0.1% stay counted. `bars`: HTML under
    the insider and deal headings (the Company page's bought-against-sold bars, 19 Nov 2026). `government`: the Government's
    offers for sale over the dates in words, said under the table that leaves them out."""
    bars = bars or {}
    ref = pd.Timestamp(ctx.ref)
    if rng is not None:
        ref, days = rng.end_ts, rng.days
    span = esc(dates.describe(rng)) if rng is not None else '12 months'
    rng = rng or dates.Range((ref - pd.Timedelta(days=days - 1)).date(), ref.date(), dates.CUSTOM)
    px, _, names = moves.lookups(ctx)
    frames = []
    elig = ctx.eligible[ctx.eligible['isin'] == isin] if isin and not ctx.eligible.empty else ctx.eligible.iloc[0:0]
    for side in ('BUY', 'SELL'):
        d = ideas.decisions(elig, ref, side, ctx.shareholding, days) if not elig.empty else pd.DataFrame()
        if not d.empty:
            frames.append(d.assign(side=side))
    d = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
    st.html(f'<h2 class="dt-h2">Insider decisions <span>promoters, directors and KMP · open market · {span} · each decision added up</span></h2>' + bars.get('insiders', ''))
    st.html(_insider_table(ctx, d, px, names, company_col=False) if not d.empty
            else f'<p class="dt-empty">No {"other " if government else ""}promoter, director or KMP traded on the market, {span}.</p>')
    if government:
        st.html(f'<p class="dt-foot">{esc(government)}; not counted as insider selling.</p>')

    dl = ctx.deals[ctx.deals['isin'] == isin] if isin and not ctx.deals.empty else ctx.deals.iloc[0:0]
    dl = dl[rng.mask(dl['date'])] if not dl.empty else dl
    rows, churn, small = _deal_rows(dl) if not dl.empty else ([], 0, 0)
    # one block's many buyers are one line naming the largest (IIFL Finance, 18 Nov 2026: ~50 buyer lines smallest first
    # under FIH Mauritius's sale buried SBI MF's ₹503 Cr); newest day first, largest first within a day
    rows = club_blocks(rows)
    rows.sort(key=lambda x: (pd.Timestamp(x['date']).normalize(), x['_v'] or 0), reverse=True)
    st.html(f'<h2 class="dt-h2">Bulk and block deals <span>{span} · matched buyer and seller on one line · a block\'s buyers on one line</span></h2>' + bars.get('deals', ''))
    st.html(_deal_table(rows, names, limit=60, company_col=False, with_year=True, now=moves.lookups(ctx)[0]))
    if churn or small or len(rows) > 60:
        v4.foot(f'<p class="dt-foot">Clubbed: <b>{churn}</b> market-maker legs, <b>{small}</b> legs under ₹1 Cr'
                + (f'; {len(rows) - 60} older deals not shown' if len(rows) > 60 else '') + '.</p>')

    sa = ctx.sast
    srows, inter, tiny = [], 0, 0
    if sa is not None and not sa.empty and 'symbol' in sa:
        sa = sa[(sa['isin'].eq(isin) | sa['isin'].isna() & sa['symbol'].astype(str).str.upper().eq(sym)) if isin and 'isin' in sa else sa['symbol'].astype(str).str.upper().eq(sym)]
        sa = sa.assign(_f=pd.to_datetime(sa['broadcast_ts'], errors='coerce', format='mixed'))
        sa = sa[rng.mask(sa['_f'])]
        if not sa.empty:
            srows, inter, tiny = _sast_rows(sa, names, with_year=True)
    st.html(f'<h2 class="dt-h2">Stake changes <span>SAST Reg 29 · {span}</span></h2>')
    st.html(_table([c for c in SAST_COLS if c[0] != 'co'], srows[:60]) if srows
            else f'<p class="dt-empty">No SAST Reg 29 filing for this company, {span}.</p>')
    if inter or tiny:
        v4.foot(f'<p class="dt-foot">Clubbed: <b>{inter}</b> inter-se transfers, <b>{tiny}</b> moves under 0.1% of the company.</p>')


# ---- Investors: every mutual fund and large investor, each a link (owner, 14 Nov 2026) ---------------------------------

DIRECTORY = [   # (title, client types, rupee floor over the period)
    ('Mutual funds', ('mutual_fund',), 0),
    ('Foreign investors', ('fpi',), 0),
    ('Insurers and pension funds', ('insurer', 'pension'), 0),
    ('AIF / PMS', ('pms_aif',), 0),
    ('Banks', ('bank',), 0),
    ('Other funds', ('fund_other',), 0),
    ('Large individuals', ('individual',), 10e7),
    ('Large companies and trusts', ('corporate', 'trust'), 10e7),
]


def investors_directory():
    """Every mutual fund, foreign investor, insurer, pension fund, AIF / PMS and bank that did a bulk or block deal, and
    the individuals and companies with Rs 10 Cr or more, each name a link to its page: what it bought and sold, net,
    deals, companies, last deal. One investor under all its spellings (participants.investor_group). Market makers and
    promoters trading their own company are not investors here. The type is read from the name (participants.RULES)."""
    ctx = load()
    if not need_data(ctx):
        return
    d = ctx.deals
    # the shared control (owner, 19 Nov 2026), to the last deal day held; it replaced 90 days / 12 months / since Oct 2025
    rg = dates.range_picker('investors', *dates.bounds(d['date'] if d is not None and not d.empty and 'date' in d else None),
                            default='1y')
    _strip(ctx, [f'bulk and block deals {esc(dates.label(rg))}', 'NSE and BSE', 'type read from the name',
                 'market makers and promoters left out'])
    st.html(v4.head_html('', 'Investors', 'Every mutual fund and large investor in the '
                         'bulk and block deals, each name a link to everything it bought and sold.'))
    if d is None or d.empty or 'client_type' not in d:
        st.html('<p class="dt-empty">No deals with a client type yet.</p>')
        return
    w = d[rg.mask(d['date'])
          & d['is_primary'].astype('boolean').fillna(False)
          & ~d['client_is_market_maker'].astype('boolean').fillna(False)
          & ~d.get('client_is_promoter', pd.Series(False, index=d.index)).astype('boolean').fillna(False)]
    if w.empty:
        st.html(f'<p class="dt-empty">No deals, {esc(dates.describe(rg))}.</p>')
        return
    gid = w['investor_group_id'].where(w['investor_group_id'].notna(), w['client_id']) if 'investor_group_id' in w else w['client_id']
    name = w['investor_group'].where(w['investor_group'].notna(), w['client_name']) if 'investor_group' in w else w['client_name']
    v = pd.to_numeric(w['value'], errors='coerce').fillna(0)
    w = w.assign(_g=gid, _n=name, _b=v.where(w['side'].eq('BUY'), 0), _s=v.where(w['side'].eq('SELL'), 0))
    g = w.groupby('_g')
    tab = pd.DataFrame({'name': g['_n'].agg(lambda s: s.mode().iloc[0] if not s.mode().empty else s.iloc[0]),
                        'type': g['client_type'].agg(lambda s: s.mode().iloc[0] if not s.mode().empty else s.iloc[0]),
                        'bought': g['_b'].sum(), 'sold': g['_s'].sum(), 'deals': g.size(),
                        'companies': g['isin'].nunique(), 'last': g['date'].max()}).reset_index()
    tab['gross'] = tab['bought'] + tab['sold']
    tab['net'] = tab['bought'] - tab['sold']
    cells = []
    for title, types, floor in DIRECTORY[:3]:
        x = tab[tab['type'].isin(types)]
        cells.append((title, str(len(x)), f'net {kit.rupees(x["net"].sum(), signed=True)}'))
    st.html(v4.tiles_html(cells))
    for title, types, floor in DIRECTORY:
        x = tab[tab['type'].isin(types) & tab['gross'].ge(floor)].sort_values('gross', ascending=False)
        st.html(f'<h2 class="v4-q">{esc(title)} <span>{len(x)} · largest first by value traded'
                + (f' · ₹{floor / 1e7:,.0f} Cr and up' if floor else '') + '</span></h2>')
        if x.empty:
            st.html('<p class="dt-empty">None in the period.</p>')
            continue
        from insiders_clean import fund_managers

        def _mgr(nm):   # the manager the fund's own name names (fund_managers.csv): one family read at a glance, funds kept apart
            m = fund_managers.manager_of(nm)[0]
            return f' <span class="mute">· {esc(m)}</span>' if m and m.lower() not in str(nm).lower() else ''
        rows = [{'n': f'<a href="{esc(kit.entity_href(r["_g"]), quote=True)}" target="_self">{esc(str(r["name"]))}</a>' + _mgr(r['name']),
                 'b': esc(kit.rupees(r['bought'])) if r['bought'] else '<span class="mute">–</span>',
                 's': esc(kit.rupees(r['sold'])) if r['sold'] else '<span class="mute">–</span>',
                 'net': f'<span class="{"up" if r["net"] > 0 else "dn" if r["net"] < 0 else ""}">{esc(kit.rupees(r["net"], signed=True))}</span>',
                 'd': str(int(r['deals'])), 'c': str(int(r['companies'])),
                 'l': esc(kit.day(r['last'], with_year=True)) if pd.notna(r['last']) else '–'} for r in x.to_dict('records')]
        st.html(_table([('n', 'Investor', 'l'), ('b', 'Bought', 'r'), ('s', 'Sold', 'r'), ('net', 'Net', 'r'),
                        ('d', 'Deals', 'r ph'), ('c', 'Companies', 'r ph'), ('l', 'Last deal', 'r ph')], rows))
    v4.foot('<p class="dt-foot">Bulk and block deals on NSE and BSE only: what an investor did in these deals, not its whole '
            'portfolio. The type is read from the name filed (a "Mutual Fund" in the name, a foreign vehicle form, an insurance '
            'company), so a fund filed under an unclear name sits in "Other funds". One investor under all its spellings.</p>')
