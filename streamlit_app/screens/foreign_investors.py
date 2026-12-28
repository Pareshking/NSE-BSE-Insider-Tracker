"""Foreign investors: what foreign portfolio investors (FPIs) bought and sold, as far as the data goes.

Owner, 28 Nov 2026: "Do we have a page to see what FII buying, like we did for Funds?" Funds is built on month-end
portfolios every fund house files stock by stock. FPIs file nothing like that, so this page cannot be Funds again: it
puts together what exists, each part with its own date and grain, and says where it stops (screens/fpi_logic.py names
the sources and the arithmetic):

  * how much foreign money came into the market (NSDL's custodian figures by day, NSE's provisional day);
  * which sectors it went to (NSDL's fortnightly report);
  * in which stocks foreign holding rose or fell between the last two quarter ends (shareholding filings), by size and
    industry, and which named FPIs over 1% added, cut, crossed 1% or fell off the list;
  * the large trades of the month so far, from bulk and block deals whose client's name reads as a foreign investor.

Nothing is monthly by stock: between quarter ends only a bulk or block deal shows an FPI trading a stock.
"""
from __future__ import annotations

import pandas as pd
import streamlit as st
from data import store

from screens import dashboard as dash
from screens import fpi_logic as fx
from screens import funds_logic as fl
from screens import period_logic as pl
from screens.ctx import load, need_data
from screens.proto import _company, _names_list, _num
from ui import charts, dates, kit, v4
from ui.kit import esc
from ui.theme import C

TOP = 15
SIZES = ['Large', 'Mid', 'Small', 'Micro']
STOCK_COLS = [('co', 'Company', 'l'), ('now', 'FPI holding', 'r'), ('pts', 'Change, points', 'r'),
              ('cr', '≈ ₹ at today\'s market cap', 'r'), ('size', 'Size', 'l')]
SIZE_COLS = [('b', 'Size', 'l'), ('n', 'Companies', 'r'), ('moves', 'Added · trimmed', 'r'), ('net', '≈ Net, ₹', 'r')]
HOLDER_COLS = [('who', 'Foreign investor', 'l'), ('co', 'Company', 'l'), ('now', 'Holds', 'r'), ('chg', 'Change, points', 'r'),
               ('st', '', 'l')]
BY_HOLDER_COLS = [('who', 'Foreign investor', 'l'), ('up', 'Added or crossed 1%', 'r'), ('down', 'Cut or under 1%', 'r'),
                  ('largest', 'Largest move', 'l')]
DEAL_COLS = [('co', 'Company', 'l'), ('net', 'Net', 'r'), ('bought', 'Bought', 'r'), ('sold', 'Sold', 'r'), ('who', 'Largest buyers', 'l')]
FUND_COLS = [('fund', 'Investor (as named in the deal)', 'l'), ('bought', 'Bought', 'r'), ('sold', 'Sold', 'r'),
             ('net', 'Net', 'r'), ('co', 'Largest position', 'l')]
CHANGE_WORD = {'new': 'Crossed 1%', 'added': 'Added', 'cut': 'Cut', 'exited': 'Under 1% or sold out'}
NOT_A_TRADE = 'Not measured: a quarter-end change, not a trade'


def _cr(v, signed: bool = True) -> str:
    f = kit._finite(v)
    return kit.rupees(f * 1e7, signed=signed) if f is not None else '—'


def _rs(v, signed: bool = True) -> str:
    f = kit._finite(v)
    return kit.rupees(f, signed=signed) if f is not None and f != 0 else '<span class="mute">–</span>'


def _q_text(q) -> str:
    return f'{pd.Timestamp(q):%d %b %Y}'


def _s(v) -> str:
    """A text cell: '' for a blank or NaN (a NaN is truthy, so `x or y` would keep it)."""
    return v if isinstance(v, str) else ''


def _nm(r: dict) -> str:
    return _s(r.get('company')) or _s(r.get('symbol'))


def _tone(v) -> str:
    f = kit._finite(v)
    return '' if f is None or f == 0 else 'up' if f > 0 else 'down'


def _pick_cascade(ind: pd.DataFrame) -> dict:
    """The industry selectboxes, each narrowed by the ones before it (as the Funds page; its own widget keys, so a pick
    there does not carry here)."""
    picks: dict = {}
    for lv in fl.levels_with_data(ind):
        opts = fl.cascade_options(ind, picks).get(lv, [])
        key = f'fi_lv_{lv}'
        if st.session_state.get(key) not in (None, 'All', *opts):
            del st.session_state[key]
        if not opts:
            continue
        v = st.selectbox(fl.LEVEL_LABEL[lv], ['All'] + opts, key=key, width=200,
                         format_func=lambda x, lv=lv: f'Every {fl.LEVEL_LABEL[lv].lower()}' if x == 'All' else x)
        picks[lv] = None if v == 'All' else v
    return picks


# ---- 1. Market flows -----------------------------------------------------------------------------------------------

@st.fragment   # a tab redraws its own section, not the page
def _flows_section(flows: pd.DataFrame, fpi: dict | None) -> None:
    nsdl = dash.flow_days(flows, 'nsdl', 'fpi', ('equity_exchange', 'equity'))
    if nsdl.empty:
        v4.question('Is foreign money coming in?', 'Not collected yet',
            'NSDL\'s daily FPI figures fill in after the market flows job has read them.', 'flows')
        return
    secondary = nsdl['segment'].iloc[0] == 'equity_exchange'
    head = st.empty()   # the answer follows the tabs under it
    grain = dates.period_tabs('fi_flow_grain', pl.GRAINS, 'month', 'Flows by')
    m = pl.flow_buckets(nsdl, grain)
    cur = m.iloc[-1]
    word = 'bought' if cur['net_cr'] >= 0 else 'sold'
    ans = f'FPIs {word} <b>{esc(dash.crore(abs(cur["net_cr"]), signed=False))}</b> {esc(pl.when_text(cur["start"], grain))}'
    if len(m) > 1:
        prev = m.iloc[-2]
        name = f'{prev["start"]:%B}' if grain == 'month' else ('week from ' if grain == 'week' else '') + prev['label']
        ans += f'; {esc(name)}: {esc(dash.crore(prev["net_cr"]))}'
    mm = pl.cut_buckets(m.assign(series='FPIs (NSDL)'), grain)
    first = pl.part_first(nsdl, mm)
    why = (f'Net equity, ₹ crore, from NSDL\'s custodian reports (reporting dates), '
           + (f'{kit.plural(int(cur["days"]), "day")} in the latest {grain}, ' if grain != 'day' else '') + f'to {kit.day(cur["last"], with_year=False)}'
           + ('. The stock exchange route only: IPOs, QIPs and other primary allotments are left out. ' if secondary else '. ')
           + (f'The first bar starts on {kit.day(first)}, where the data does. ' if first is not None else '')
           + pl.part_note(mm, grain)
           + 'Market-wide: NSDL does not say which stocks.')
    if fpi and fpi.get('nse_net') is not None:
        why += (f' NSE\'s provisional figure for {kit.day(fpi["nse_day"], with_year=False)} (the exchanges\' cash market, same '
                f'evening, latest day only): {dash.crore(fpi["nse_net"])}.')
    with head.container():
        v4.question('Is foreign money coming in?', ans + ' ' + v4.chip('Context, not a stock signal'), why, 'flows')
    st.altair_chart(dash.flows_chart(mm, grain.capitalize()), width='stretch')
    nets = pl.period_nets(nsdl)
    if len(nets) > 1:
        st.html(f'<p><b>Net over each period to {kit.day(nets[0]["end"])}</b></p>'
                + charts.delta_bars([(r['label'], r['net_cr'], f'from {kit.day(r["start"])}' if r['code'] != 'day' else 'latest report')
                                     for r in nets], fmt=dash.crore).replace('<div class="cg-delta">', '<div class="cg-delta wide">', 1)
                + '<p class="v4-why">Each period holds the shorter ones above it, so the bars are not added together.</p>')


# ---- 2. Sectors ----------------------------------------------------------------------------------------------------

@st.fragment
def _sectors_section() -> None:
    df = store.table('fpi_sector_flows')
    periods = pl.sector_periods(df)
    if not periods:
        v4.question('Which sectors are foreign investors buying?', 'Not collected yet',
            'NSDL\'s fortnightly sector-wise FPI report fills in after the market flows job has read it.', 'sectors')
        return
    head = st.empty()   # the answer follows the tabs under it
    w = pl.sector_window(df, dates.period_tabs('fi_sector_span', periods, pl.SECTOR_DEFAULT, 'Sector period'))
    x = w['x']
    top_in = x[x['net_equity_cr'] > 0].head(3)['sector'].tolist()
    top_out = x[x['net_equity_cr'] < 0].sort_values('net_equity_cr').head(3)['sector'].tolist()
    ans = ('In: ' + _names_list(top_in, 3) if top_in else 'No sector bought') + ('; out: ' + _names_list(top_out, 3) if top_out else '')
    why = (f'Net FPI equity investment by sector, {pl.sector_span(w)} (NSDL, fortnightly, published a few days after; BSE\'s sector names). '
           f'All sectors together: {dash.crore(x["net_equity_cr"].sum())}, IPOs, QIPs and other primary buying included, so it is not the exchange-only figure above. NSDL gives no daily or weekly figure by sector, so a fortnight is '
           'the shortest period.' + (' Each fortnight is as the next report restated it.' if w['n'] > 1 else ''))
    with head.container():
        v4.question('Which sectors are foreign investors buying?', ans + ' ' + v4.chip('Context, not a stock signal'), why, 'sectors')
    st.html(dash.hbar_chart(x, 'sector', 'net_equity_cr'))


# ---- 3. Stocks: quarter-end holding change --------------------------------------------------------------------------

def _stock_rows(df: pd.DataFrame) -> list[dict]:
    rows = []
    for r in df.head(TOP).to_dict('records'):
        rows.append({'co': _company(_nm(r), _s(r.get('symbol'))),
                     'now': _num(r.get('fpi'), '{:.2f}%'),
                     'pts': f'<b>{_num(r.get("fpi_change_pts"), "{:+.2f}")}</b>',
                     'cr': _cr(r.get('approx_cr')) if kit._finite(r.get('approx_cr')) is not None else _num(None),
                     'size': esc(_s(r.get('mcap_bucket'))) or _num(None)})
    return rows


def _stocks_section(rq: dict | None, mv: pd.DataFrame, ind: pd.DataFrame, picks: dict, filtered: bool, n: int = 1) -> None:
    if rq is None:
        v4.question('In which stocks did foreign investors add or trim?', 'No foreign holding read yet',
            'The company snapshot has no FPI holding figure: it is built nightly from the shareholding filings.', 'stocks')
        return
    q = _q_text(rq['quarter'])
    v = fx.lists(mv)
    before = 'the quarter before' if n == 1 else f'{_q_text(pl.quarter_back(rq["quarter"], n))}'
    span = {1: 'quarter', 2: 'two quarters', 4: 'year'}[n]
    tag = '' if n == 1 else f'-{n}-quarters'
    why = (f'Each company\'s share held by foreign portfolio investors (SEBI Category I and II) at the quarter end {q} against '
           f'{before}, in points of the company, so a split or bonus does not move it. {v["n_all"]:,} companies compared'
           + (' after the filters above' if filtered else '')
           + f'; {v["n_flat"]:,} moved by less than {fx.MIN_PTS:g} points. Foreign direct investment, foreign sovereign funds '
             'and depositories (ADRs, GDRs) are not in it. "≈ ₹" is the points times today\'s market cap: an estimate that '
             'carries any price move since the quarter end, not what was paid. Filed up to several weeks after the quarter end.')
    names = [_nm(r) for r in v['added'].head(3).to_dict('records')]
    v4.question(f'In which stocks did foreign investors add the most, {span} to {q}?',
        (_names_list(names, 3) if names else f'No company gained {fx.MIN_PTS:g} points or more') + ' ' + v4.chip(NOT_A_TRADE),
        why, 'stocks')
    if len(v['added']):
        st.html(v4.table_html(STOCK_COLS, _stock_rows(v['added'])))
        v4.csv_button(fx.export_movers(v['added']), f'foreign-investors-added-{pd.Timestamp(rq["quarter"]):%Y-%m-%d}{tag}.csv', 'fi_csv_added',
                      ('nse', 'bse'))
    names = [_nm(r) for r in v['trimmed'].head(3).to_dict('records')]
    v4.question('And trim the most?', (_names_list(names, 3) if names else f'No company lost {fx.MIN_PTS:g} points or more'),
        f'{kit.plural(v["n_added"], "company", "companies")} gained {fx.MIN_PTS:g} points or more, {v["n_trimmed"]:,} lost as much.', 'trimmed')
    if len(v['trimmed']):
        st.html(v4.table_html(STOCK_COLS, _stock_rows(v['trimmed'])))
        v4.csv_button(fx.export_movers(v['trimmed']), f'foreign-investors-trimmed-{pd.Timestamp(rq["quarter"]):%Y-%m-%d}{tag}.csv', 'fi_csv_trimmed',
                      ('nse', 'bse'))

    sz = fx.by_size(mv)
    if not sz.empty:
        best = sz.sort_values('net_cr', ascending=False).iloc[0]
        v4.question('Large, mid, small or micro: where did foreign holding rise?',
            f'Most into {esc(best["bucket"].lower())} caps ({esc(_cr(best["net_cr"]))})' if best['net_cr'] > 0
            else 'Net lower in every size',
            'Estimated net rupees (points times market cap today) of the companies that moved by '
            f'{fx.MIN_PTS:g} points or more, per size (market cap rank on the latest day: top 100 Large, 101-250 Mid, 251-500 '
            'Small, the rest Micro).', 'size')
        st.html(v4.table_html(SIZE_COLS, [{'b': esc(r['bucket']), 'n': f'{r["companies"]:,}', 'moves': f'{r["added"]:,} · {r["trimmed"]:,}',
                                    'net': f'<b>{esc(_cr(r["net_cr"]))}</b>'} for r in sz.to_dict('records')]))

    lvl = fl.next_level(ind, picks)
    ru = fl.rollup(fx.sector_input(mv), ind, lvl)
    if lvl is not None and not ru.empty:
        word = fl.LEVEL_LABEL[lvl].lower()
        best, worst = ru.iloc[0], ru.iloc[-1]
        ans = f'Most into <b>{esc(best["label"])}</b> ({esc(_cr(best["net_cr"]))})' if best['net_cr'] > 0 else f'No {word} gained'
        if worst['net_cr'] < 0:
            ans += f'; most out of <b>{esc(worst["label"])}</b> ({esc(_cr(worst["net_cr"]))})'
        v4.question(f'Which {word} did foreign holding move into?', ans,
            f'Estimated net rupees per {word} from the holdings above (not NSDL\'s sector report, which is a flow of '
            'money; this is the change in what foreign investors held, by company, at the quarter end).', 'holding-sectors')
        chart = charts.diverging_bars(ru)
        if chart is not None:
            st.altair_chart(chart, width='stretch')


# ---- 4. Named foreign investors over 1% ------------------------------------------------------------------------------

def _named_rows(df: pd.DataFrame, names: dict) -> list[dict]:
    rows = []
    for r in df.head(TOP).to_dict('records'):
        who = (f'<a href="{esc(kit.entity_href(r["holder_key"]), quote=True)}" target="_self">{esc(r["holder_name"] or r["holder_key"])}</a>')
        rows.append({'who': who, 'co': _company(names.get(r['symbol']) or r['symbol'], r['symbol']),
                     'now': _num(r.get('pct_of_company'), '{:.2f}%'), 'chg': f'<b>{_num(r.get("pct_change"), "{:+.2f}")}</b>',
                     'st': v4.chip(CHANGE_WORD[r['change']], 'up' if r['change'] in ('new', 'added') else 'dn')})
    return rows


def _named_section(holders: pd.DataFrame, rq: dict | None, keep: tuple, names: dict, prices: pd.DataFrame | None = None) -> None:
    q = rq['quarter'] if rq else None
    ch = fl.apply_isins(fx.named_changes(holders, q, prices=prices), *keep) if q is not None else pd.DataFrame()
    why = ('Foreign portfolio investors the shareholding filing names above 1% of a company, '
           f'{_q_text(q) if q is not None else "—"} against the quarter before, in points of the company. '
           '"Crossed 1%": named now, not before. "Under 1% or sold out": named before, not now; the filing does not say which. '
           'A fund below 1% is never named. BSE-only companies are not read yet.')
    if ch is None or ch.empty:
        v4.question('Which named foreign investors moved?', 'No named foreign investor moved by '
            f'{fx.MIN_PTS:g} points or more' if q is not None else 'No quarter to compare yet', why, 'named')
        return
    up = ch[ch['change'].isin(['new', 'added'])].sort_values('pct_change', ascending=False)
    dn = ch[ch['change'].isin(['cut', 'exited'])].sort_values('pct_change')
    lead = (f'Largest add: <b>{esc(up.iloc[0]["holder_name"])}</b> in {esc(names.get(up.iloc[0]["symbol"]) or up.iloc[0]["symbol"])} '
            f'({esc(_num(up.iloc[0]["pct_change"], "{:+.2f}"))} points)' if len(up) else 'No named foreign investor added')
    v4.question('Which named foreign investors moved?', lead + ' ' + v4.chip(NOT_A_TRADE), why, 'named')
    st.html('<p><b>Added or crossed 1%</b></p>' + (v4.table_html(HOLDER_COLS, _named_rows(up, names)) if len(up)
            else '<p class="dt-empty">None.</p>'))
    st.html('<p><b>Cut or fell under 1%</b></p>' + (v4.table_html(HOLDER_COLS, _named_rows(dn, names)) if len(dn)
            else '<p class="dt-empty">None.</p>'))
    v4.csv_button(fx.export_named(ch, names), f'foreign-investors-named-holders-{pd.Timestamp(q):%Y-%m-%d}.csv', 'fi_csv_named', ('nse',))
    bh = fx.by_holder(ch)
    if not bh.empty:
        st.html('<p><b>Which foreign investors moved in the most companies</b></p>' + v4.table_html(BY_HOLDER_COLS, [
            {'who': f'<a href="{esc(kit.entity_href(r["holder_key"]), quote=True)}" target="_self">{esc(r["holder"] or r["holder_key"])}</a>',
             'up': f'{r["up"]:,}', 'down': f'{r["down"]:,}',
             'largest': f'{esc(_num(r["largest_pts"], "{:+.2f}"))} points in {esc(names.get(r["largest_symbol"]) or str(r["largest_symbol"]))}'}
            for r in bh.head(TOP).to_dict('records')]))


# ---- 5. Bulk and block deals ---------------------------------------------------------------------------------------

WIDE = 'Also funds the name does not place'
STRICT = 'Foreign by name'
DAY_COLS = [('who', 'Investor, as named', 'l'), ('co', 'Company', 'l'), ('side', '', 'l'), ('feed', 'Deal', 'l'), ('qty', 'Shares', 'r'),
            ('price', 'Price', 'r'), ('val', 'Value', 'r'), ('pct', '% of company value', 'r'), ('why', 'Read as foreign because', 'l')]


def _daily_chart(dn: pd.DataFrame):
    import altair as alt

    from ui.charts import BUY, SELL
    d = dn.assign(label=dn['date'].dt.strftime('%d %b'), side=dn['net_cr'].ge(0).map({True: 'Bought', False: 'Sold'}))
    bars = alt.Chart(d).mark_bar(cornerRadius=2).encode(
        x=alt.X('label:N', sort=d['label'].tolist(), title=None, axis=alt.Axis(labelAngle=-45, grid=False)),
        y=alt.Y('net_cr:Q', title=None, axis=alt.Axis(format='~s', tickCount=5, labelExpr="'₹' + datum.label + ' Cr'")),
        color=alt.Color('side:N', scale=alt.Scale(domain=['Bought', 'Sold'], range=[BUY, SELL]), legend=None),
        tooltip=[alt.Tooltip('label:N', title='Day'), alt.Tooltip('net_cr:Q', title='Net ₹ Cr', format=',.1f'),
                 alt.Tooltip('bought_cr:Q', title='Bought ₹ Cr', format=',.1f'), alt.Tooltip('sold_cr:Q', title='Sold ₹ Cr', format=',.1f'),
                 alt.Tooltip('deals:Q', title='Deal legs')])
    zero = alt.Chart(pd.DataFrame({'y': [0]})).mark_rule(color=C['ink-4'], strokeWidth=1).encode(y='y:Q')
    return dash._chart_base((bars + zero).properties(height=220))


def _daily_deals(ctx, keep: tuple, syms: dict, ref: pd.Timestamp, types: tuple) -> None:
    """Every foreign-investor deal leg of one day (the latest with a deal by default) and the daily net of the last 30
    days that had one. The 90 days before `ref` are searched for days."""
    d = fl.apply_isins(fl.deal_rows(ctx.deals, ref - pd.Timedelta(days=89), ref, types=types), *keep)
    days = sorted(pd.to_datetime(d['date']).dt.normalize().unique(), reverse=True) if d is not None and not d.empty else []
    why = ('One line per deal leg the exchanges published that day, with the rule that read the client as foreign. '
           'Bulk: one client trading 0.5% or more of a company in a day. Block: one trade in the block window. '
           'Promoters and market makers are out. The type is read from the name, so an investor under a plain name is missing: '
           'this is a floor.')
    if not days:
        v4.question('What did foreign investors trade each day in large deals?', 'No foreign investor deal in the last 90 days', why, 'daily')
        return
    key = 'fi_deal_day'
    if st.session_state.get(key) not in days:
        st.session_state.pop(key, None)
    day = st.selectbox('Day', days, key=key, width=220, format_func=lambda x: kit.day(x),
                       help='The days of the last 90 that have a foreign investor deal, latest first')
    rows = fx.day_rows(d, day)
    bought, sold = rows.loc[rows['_v'] > 0, '_v'].sum(), -rows.loc[rows['_v'] < 0, '_v'].sum()
    ans = (f'Bought <b>{esc(kit.rupees(bought))}</b>, sold <b>{esc(kit.rupees(sold))}</b> in {kit.plural(len(rows), "deal leg")}'
           f'; net <b>{esc(kit.rupees(bought - sold, signed=True))}</b>')
    v4.question(f'What did foreign investors trade on {kit.day(day)}?', ans + ' ' + v4.chip('Context, not a stock signal'), why, 'daily')
    table = []
    for r in rows.head(50).to_dict('records'):
        buy = r['_v'] > 0
        feed = {'bulk': 'Bulk', 'block': 'Block', 'block,bulk': 'Both feeds'}.get(str(r.get('feeds')), '')
        table.append({'who': esc(_s(r.get('_who')) or _s(r.get('client_name'))),
                      'co': _company(_s(r.get('company')), syms.get(r.get('isin')) or _s(r.get('nse_symbol'))),
                      'side': v4.chip('Bought' if buy else 'Sold', 'up' if buy else 'dn'), 'feed': esc(feed),
                      'qty': esc(kit.shares(r.get('quantity'))), 'price': _num(r.get('price'), '{:,.2f}'),
                      'val': f'<b>{esc(kit.rupees(abs(r["_v"])))}</b>', 'pct': _num(r.get('pct_of_mcap'), '{:.3f}%'),
                      'why': esc(fx.read_as(r)) or _num(None)})
    st.html(v4.table_html(DAY_COLS, table))
    v4.csv_button(fx.export_deals(rows), f'foreign-investor-deals-{pd.Timestamp(day):%Y-%m-%d}.csv', 'fi_csv_day', ('nse', 'bse'))
    if len(rows) > 50:
        st.html(f'<p class="qa-why">The 50 largest of {len(rows):,} legs.</p>')
    dn = fx.daily_net(d)
    if len(dn) > 1:
        st.html(f'<p><b>Net by day, the last {len(dn)} days with a foreign investor deal</b></p>')
        st.altair_chart(_daily_chart(dn), width='stretch')
        st.html('<p class="qa-why">Days with no foreign investor deal are not drawn: a quiet day and a day the exchange feed missed '
                'look the same.</p>')


def _deals_section(ctx, keep: tuple, syms: dict) -> tuple | None:
    """The daily part and the period totals; returns the period's (start, end) for the coverage section."""
    ref = pd.Timestamp(ctx.ref) if ctx.ref is not None else pd.Timestamp.today().normalize()
    if ctx.deals is None or ctx.deals.empty:
        v4.question('What did foreign investors trade in large deals?', 'No bulk or block deals yet', '', 'daily')
        return
    with st.container(key='fi_type_bar'):
        who = st.segmented_control('Which clients', [STRICT, WIDE], default=STRICT, required=True, key='fi_deal_who',
                                   help='Foreign by name: global banks, sovereign and foreign pension funds, foreign vehicle forms '
                                        '(PTE, Mauritius, SICAV, LLC ...). The wider list adds funds whose name does not say whether '
                                        'they are foreign or domestic AIFs: low confidence, some are not foreign at all.',
                                   label_visibility='collapsed') or STRICT
    types = fx.DEAL_TYPES_WIDE if who == WIDE else fx.DEAL_TYPES
    _daily_deals(ctx, keep, syms, ref, types)
    mtd = f'{ref:%B} so far'
    codes = {'mtd': mtd, **{c: dates.PRESETS[c][0] for c in ('1w', '1m', '3m', '6m', 'ytd', '1y')}}
    span = dates.period_tabs('fi_deal_span', codes, 'mtd', 'Deals period')
    start, end = ((ref.replace(day=1), ref) if span == 'mtd'
                  else map(pd.Timestamp, dates.preset_range(span, *dates.bounds(ctx.deals['date'], hi=ref))))
    d = fl.apply_isins(fl.deal_rows(ctx.deals, start, end, types=types), *keep)
    why = (f'Bulk and block deals of {pl.span_text(start, end)} where the client\'s name reads as a foreign investor; '
           'promoters and market makers are out. The type is read from the name, never confirmed. '
           'A bulk deal is one client trading 0.5% or more of a company in a day; a block deal is one trade in the block window. '
           'Most FPI trading is neither, so this is a floor, not total FPI buying.')
    bs, bf = fl.deals_by_stock(d), fl.deals_by_fund(d)
    if bs.empty:
        v4.question('What did foreign investors trade in large deals, over the period?', 'No foreign investor deal in this period', why, 'deals')
        return start, end
    b = bs[bs['net'] > 0].sort_values('net', ascending=False)
    s = bs[bs['net'] < 0].sort_values('net')
    ans = (f'Bought most: <b>{esc(str(b.iloc[0]["company"]))}</b> ({esc(_rs(b.iloc[0]["net"]))})' if len(b) else 'No net buying')
    if len(s):
        ans += f'; sold most: <b>{esc(str(s.iloc[0]["company"]))}</b> ({esc(_rs(s.iloc[0]["net"]))})'
    v4.question('What did foreign investors trade in large deals, over the period?', ans, why, 'deals')

    def rows(df):
        return [{'co': _company(r['company'], syms.get(r['isin'])), 'net': f'<b>{_rs(r["net"])}</b>', 'bought': _rs(r['bought'], False),
                 'sold': _rs(r['sold'], False),
                 'who': esc(', '.join(map(str, r['top_buyers'][:3]))) + (f' +{r["buyers"] - 3} more' if r['buyers'] > 3 else '')}
                for r in df.head(TOP).to_dict('records')]
    st.html('<p><b>Bought</b></p>' + (v4.table_html(DEAL_COLS, rows(b)) if len(b) else '<p class="dt-empty">None.</p>'))
    st.html('<p><b>Sold</b></p>' + (v4.table_html(DEAL_COLS, rows(s)) if len(s) else '<p class="dt-empty">None.</p>'))
    st.html('<p><b>By investor, as named in the deal</b></p>' + v4.table_html(FUND_COLS, [
        {'fund': esc(str(r['fund'])), 'bought': _rs(r['bought'], False), 'sold': _rs(r['sold'], False), 'net': f'<b>{_rs(r["net"])}</b>',
         'co': _company(r['largest'], syms.get(r['largest_isin']))} for r in bf.head(TOP).to_dict('records')]))

    return start, end


def _pct(v) -> str:
    return f'{v:.1f}%' if v is not None else '—'


def _coverage_section(ctx, flows: pd.DataFrame, start, end) -> None:
    """How much of FPIs' gross buying on the exchanges the named large deals are, over the deals period above."""
    q = 'How much of foreign buying do these large deals show?'
    cov = fx.coverage(flows, fl.deal_rows(ctx.deals, start, end, types=fx.DEAL_TYPES),
                      fl.deal_rows(ctx.deals, start, end, types=fx.DEAL_TYPES_WIDE), start, end)
    if cov is None:
        v4.question(q, 'Not measurable yet', 'NSDL\'s gross FPI purchases for this period are not loaded yet (they arrive a day late), so there is nothing to compare with.', 'coverage')
        return
    s, w = cov['strict'], cov['wide']
    route = ('stock exchange route (IPOs and other primary allotments left out)' if cov['segment'] == 'equity_exchange'
             else 'equity total (the exchange route is not held)')
    span = f'{kit.day(cov["start"], with_year=False)} to {kit.day(cov["end"])}'
    ans = (f'Named deals are <b>{esc(_pct(s["pct_buy"]))}</b> of FPI gross purchases' if s['pct_buy'] is not None
           else 'No gross purchases to compare with')
    if w['pct_buy'] is not None and w['bought_cr'] > s['bought_cr']:
        ans += f' ({esc(_pct(w["pct_buy"]))} with the funds the name does not place)'
    why = (f'FPI deal buying over {span} as a share of NSDL\'s FPI gross purchases for the same days, {route}, {kit.plural(cov["days"], "NSDL reporting day")}.'
           ' Gross, not net: NSDL\'s net is what is left after sales, and a deal that one FPI sells to another '
           'is a buy and a sell here. The two sides match to within a session at each end (NSDL reports a day later), and the '
           'size and industry filters do not apply. The share is a floor: clients the name does not show as foreign are not in '
           'the deals, while NSDL counts every FPI custody account, including the hedges of P-notes.')
    v4.question(q, ans + ' ' + v4.chip('Context, not a stock signal'), why, 'coverage')
    cr = lambda v: _cr(v, signed=False)   # noqa: E731
    rows = [
        {'k': 'FPI gross purchases (NSDL)', 'a': f'<b>{esc(cr(cov["gross_buy_cr"]))}</b>', 'b': '', 'c': ''},
        {'k': 'Bought in large deals, foreign by name', 'a': esc(cr(s['bought_cr'])), 'b': f'<b>{esc(_pct(s["pct_buy"]))}</b>',
         'c': f'{kit.plural(s["legs"], "deal leg")}, bought and sold'},
        {'k': 'Bought in large deals, plus funds the name does not place', 'a': esc(cr(w['bought_cr'])),
         'b': f'<b>{esc(_pct(w["pct_buy"]))}</b>', 'c': kit.plural(w['legs'], 'deal leg')},
        {'k': 'Not in a named large deal, foreign by name', 'a': esc(cr(max(cov['gross_buy_cr'] - s['bought_cr'], 0.0))),
         'b': f'<b>{esc(_pct(100 - s["pct_buy"] if s["pct_buy"] is not None else None))}</b>',
         'c': 'small slices, other names, other days'},
        {'k': 'Net: NSDL, and deals foreign by name', 'a': esc(dash.crore(cov['net_cr'])), 'b': esc(dash.crore(s['net_cr'])), 'c': 'both net of sales'}]
    st.html(v4.table_html([('k', 'Over the period', 'l'), ('a', '₹', 'r'), ('b', 'Share of gross purchases', 'r'), ('c', '', 'l')], rows))
    if s['pct_buy'] is not None:
        st.html(f'<p class="qa-why"><b>At ₹1,00,000 Cr of FPI buying</b> that share would be about '
                f'<b>{esc(kit.rupees(s["pct_buy"] / 100 * 1e5 * 1e7))}</b> in named large deals (up to '
                f'{esc(kit.rupees((w["pct_buy"] or s["pct_buy"]) / 100 * 1e5 * 1e7))} with the unplaced funds), and the rest in trades '
                'too small to be disclosed, or by clients whose name does not show them as foreign.</p>')


# ---- The page ------------------------------------------------------------------------------------------------------

def render():
    ctx = load()
    if not need_data(ctx):
        return
    snap = store.snapshot()
    flows = store.table('market_flows')
    sec = ctx.securities
    syms = dict(zip(sec['isin'], sec['nse_symbol'])) if sec is not None and not sec.empty and 'nse_symbol' in sec else {}


    fpi = dash.fpi_kpi(flows)
    rq = fx.reference_quarter(snap)
    mv_all = fx.movers(snap, rq['quarter']) if rq else fx.movers(None, None)
    v_all = fx.lists(mv_all)

    parts = []
    if fpi and fpi.get('mtd') is not None:
        parts.append(f'FPIs have {"bought" if fpi["mtd"] >= 0 else "sold"} <b>{esc(dash.crore(abs(fpi["mtd"]), signed=False))}</b>'
                     f' in {pd.Period(fpi["month"], "M").strftime("%B")} so far' + (' in the market' if fpi.get('secondary') else ''))
    if rq and v_all['n_all']:
        parts.append(f'their holding rose in <b>{kit.plural(v_all["n_added"], "company", "companies")}</b> and fell in '
                     f'<b>{v_all["n_trimmed"]:,}</b> in the quarter to {_q_text(rq["quarter"])}')
    head = '; '.join(parts)
    v4.head('Foreign investors', (head[:1].upper() + head[1:]) if head else 'Foreign investor data fills in as the nightly tables arrive',
            'Market flows and sectors by day and fortnight, stocks by quarter, large deals as filed. Foreign investors file no '
            'holdings stock by stock between quarter ends.',
            'NSDL and NSE flows, each with its own date · shareholding filings, quarterly · bulk and block deals', sec='foreign')

    if fpi and fpi.get('mtd') is not None:
        first = ('FPI net, ' + pd.Period(fpi['month'], 'M').strftime('%b') + ' to date', dash.crore(fpi['mtd']),
                 f'NSDL, {"stock exchange route, " if fpi.get("secondary") else ""}to {kit.day(fpi["last"], with_year=False)}'
                 + (f' · {pd.Period(fpi["prev_month"], "M").strftime("%b")}: {dash.crore(fpi["prev"])}' if fpi.get('prev') is not None
                    and fpi.get('prev_month') else ''),
                 _tone(fpi['mtd']))
    else:
        first = ('FPI net, equity', '—', 'NSDL: not collected yet')
    second = (f'NSE, {kit.day(fpi["nse_day"], with_year=False)}', dash.crore(fpi['nse_net']), 'provisional, cash market, one day',
              _tone(fpi['nse_net'])) if fpi and fpi.get('nse_net') is not None else ('NSE, latest day', '—', 'not collected yet')
    third = ('Holding up · down', f'{v_all["n_added"]:,} · {v_all["n_trimmed"]:,}',
             f'companies by {fx.MIN_PTS:g} points or more, quarter to {_q_text(rq["quarter"])}') if rq and v_all['n_all'] else \
        ('Holding up · down', '—', 'needs two quarters of FPI holding')
    fourth = ('Filed that quarter', f'{rq["filed"]:,} of {rq["total"]:,}', 'companies with an FPI figure') if rq else \
        ('Filed that quarter', '—', 'no FPI holding read yet')
    v4.tiles([first, second, third, fourth])
    v4.jump([('flows', 'Money in'), ('sectors', 'Sectors'), ('stocks', 'Stocks'), ('size', 'By size'), ('named', 'Named investors'),
             ('daily', 'Deals by day'), ('deals', 'Deals over a period'), ('coverage', 'How much they show'),
             ('complete', 'What this does not show')])

    _flows_section(flows, fpi)
    _sectors_section()

    # Filters for the stock lists, the named investors and the deals
    ind = fl.industry_frame(store.table('industry'), sec)
    with st.container(key='fi_filters', horizontal=True, vertical_alignment='bottom', gap='small'):
        sizes = st.pills('Company size', SIZES, selection_mode='multi', key='fi_size',
                         help='By market cap rank on the latest day: top 100 Large, 101-250 Mid, 251-500 Small, the rest Micro. '
                              'Applies to the stocks, named investors and large deals below.')
        picks = _pick_cascade(ind)
    keep = (fl.mcap_isins(ctx.prices, sizes), fl.filter_isins(ind, picks))
    mv = fl.apply_isins(mv_all, *keep)
    sh = ctx.shareholding
    n = dates.period_tabs('fi_hold_span', pl.holding_periods(mv_all, sh, rq['quarter']) if rq else {}, 1, 'Holding change over',
                          help='The change in foreign holding to the latest quarter end. The named investors further down stay on one quarter.')
    _stocks_section(rq, pl.holding_moves(mv, sh, rq['quarter'], n) if rq else mv, ind, picks, any(k is not None for k in keep), n)
    names = dict(zip(snap['symbol'], snap['company'])) if snap is not None and not snap.empty and {'symbol', 'company'} <= set(snap.columns) else {}
    _named_section(store.table('public_holders'), rq, keep, names, ctx.prices)
    rng = _deals_section(ctx, keep, syms)
    if rng:
        _coverage_section(ctx, flows, *rng)

    lines = ['<b>Who is counted:</b> foreign portfolio investors of SEBI Category I and II. Foreign direct investment, foreign '
             'venture capital, foreign sovereign funds and overseas depositories (ADRs, GDRs) are filed in other lines and are not '
             'counted, so a company with large ADR holders shows a lower foreign figure than the filing\'s "foreign" total.',
             '<b>Holdings are quarter-end:</b> no source we collect shows an FPI\'s holding in a stock between quarter ends. The '
             'stock lists are the change between two filings; what happened inside the quarter, or since, is not in them.']
    if rq:
        lines.append(f'<b>Filed:</b> {rq["filed"]:,} of {rq["total"]:,} companies with an FPI figure have filed the quarter ended '
                     f'{_q_text(rq["quarter"])} or later; the rest are not in the lists above.')
    lines.append('<b>Market flows</b> are NSDL\'s custodian figures (reported a day after) and, for the latest day only, NSE\'s '
                 'provisional figure; NSE gives no history, so its days are those kept since the nightly began. Derivatives and '
                 'debt are not shown. NSDL\'s DII pages are not read.')
    v4.question('What does this page not show?', 'FPI buying by stock between quarter ends', '', 'complete')
    st.html(''.join(f'<p class="qa-why">{x}</p>' for x in lines))
    v4.deeper([('funds', 'Funds', 'What mutual fund managers bought and sold'),
               ('investor-flows', 'Investor flows', 'Fund and foreign investor trades in bulk and block deals'),
               ('ownership', 'Holders', 'Quarterly holdings, every fund (shareholding filings)')], sec='foreign')
