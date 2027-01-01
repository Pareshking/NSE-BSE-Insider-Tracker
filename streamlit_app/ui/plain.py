"""The plain kit: the pieces of the design the owner approved on 27 Dec 2026 (27 pages on the canvas; votes in docs/TODO.md). Phone first.
Every function returns trusted HTML for `show`; text from the data is escaped by the caller through `esc`. Colours are the theme's
`p-*` tokens. The rules: a share of the company before rupees, blue bought and orange sold or a warning, a word beside every colour, one
thought a line, no scores and no past returns."""
from __future__ import annotations

import html
import math

import pandas as pd
import streamlit as st
from ui.theme import C

from insiders_clean import plain_words as w
from insiders_clean import week

I, M, L, B, W, G, B2 = (C[k] for k in ('p-ink', 'p-mute', 'p-line', 'p-blue', 'p-warn', 'p-grey', 'p-blue2'))
num = week.num

MAIN = [('', 'This week'), ('evidence', 'Evidence'), ('my-stocks', 'My stocks')]   # Evidence in the middle (owner, 31 Dec 2026)
GROUPS = [('Who is buying and selling', [('insiders', 'Insiders'), ('funds', 'Funds'), ('new-and-exits', 'New and exits'), ('foreign-investors', 'Foreign'), ('deals', 'Big deals'), ('investors', 'Investors'), ('sectors', 'Sectors')]),
          ('What can hurt', [('warnings', 'Warnings'), ('stakes', 'Stakes'), ('dates', 'Dates'), ('offers', 'Offers')]),
          ('Look it up', [('ideas', 'All ideas'), ('results', 'Results'), ('filings-all', 'Filings'), ('about', 'About the data')])]
# Every page that is not in the menu belongs to one that is: its tab stays marked
UNDER = {'week': '', 'company': '', 'company-full': '', 'watchlist': 'my-stocks'}


def esc(v) -> str:
    return html.escape('' if v is None else str(v), quote=True)


def show(body: str) -> None:
    """Trusted HTML. Streamlit's html block takes out every drawing (its cleaner allows HTML only), so a body with one goes through
    markdown, on one line so that no blank line ends the block."""
    if '<svg' in body:
        st.markdown(f'<div class="pl">{" ".join(body.split(chr(10)))}</div>', unsafe_allow_html=True)
    else:
        st.html(f'<div class="pl">{body}</div>')


# ---- the frame ---------------------------------------------------------------------------------------------------------------

def header(path: str, late: str = '', wide: bool = False) -> None:
    """The top line, the evidence tabs on an evidence page, and the phone's bottom bar. `path`: the page's address."""
    path = path.removesuffix('-full')
    grp = next((g for _, g in GROUPS if path in [a for a, _ in g]), None)
    main = UNDER.get(path, 'evidence') if path not in [a for a, _ in MAIN] else path
    cur = lambda c: ' aria-current="page"' if c else ''  # noqa: E731
    links = ''.join(f'<a href="/{a}" target="_self"{cur(a == main)}>{t}</a>' for a, t in MAIN)
    tabs = ('<nav class="tabs" aria-label="Evidence">' + ''.join(f'<a href="/{a}" target="_self"{cur(a == path)}>{t}</a>' for a, t in [('evidence', 'All')] + grp) + '</nav>') if grp else ''
    with st.container(key='pl_head'):
        show(f'<header><div class="top"><a class="lg" href="/" target="_self">Insiders</a><nav class="dm" aria-label="Main">{links}</nav>'
             f'<a class="fs" href="/my-stocks" target="_self">Find a stock</a></div>{tabs}</header>{f"<p class=late>{esc(late)}</p>" if late else ""}'
             f'<nav class="bot" aria-label="Main sections">{links}</nav>{"<i class=pl-wide></i>" if wide else ""}')


def footer(ref) -> None:
    show(f'<div class="foot"><p>Filings to {w.day(ref, True)}. Public filings from NSE, BSE, NSDL and the fund houses, cleaned here. Reasons to read, not advice to buy.</p>'
         '<a href="/about" target="_self">About the data</a><a href="/dashboard" target="_self">Older pages</a><a href="/glossary" target="_self">What the words mean</a></div>')


def page():
    """The block every plain page is drawn in (its CSS closes Streamlit's own gaps)."""
    return st.container(key='pl_page')


def two():
    """The design's two columns: the finding on the left, the rows on the right; one under the other on a phone."""
    a, b = st.columns([5, 6])
    return a, b.container(key='pl_right')


# ---- words and rows ----------------------------------------------------------------------------------------------------------

def h1(title: str, sub: str = '') -> str:
    return f'<h1>{title}</h1>' + (f'<p class="as">{sub}</p>' if sub else '')


def h2(t: str, s: str = '') -> str:
    return f'<div class="h2"><h2>{t}</h2>' + (f'<p>{s}</p>' if s else '') + '</div>'


def note(t: str) -> str:
    return f'<p class="sm" style="margin: 8px 0 12px">{t}</p>'


def btn(href: str, t: str, alt: bool = False) -> str:
    return f'<a class="btn{" alt" if alt else ""}" href="{esc(href)}" target="_self">{t}</a>'


def lnk(href: str, a: str, b: str = '') -> str:
    return f'<a class="lnk" href="{esc(href)}" target="_self"><span><b>{a}</b><span class="sm">{b}</span></span><span aria-hidden="true">›</span></a>'


def co(symbol, full: bool = False) -> str:
    """A company's address."""
    from urllib.parse import quote
    return f'/company{"-full" if full else ""}?symbol={quote(str(symbol), safe="")}' if symbol else ''


def grid(rows, one: bool = False) -> str:
    st_ = ' style="grid-template-columns: 1fr; gap: 2px"' if one else ''
    dt = f' style="font-size: 15px; font-weight: 600; color: {I}; margin-top: 8px"' if one else ''
    return f'<dl class="g"{st_}>' + ''.join(f'<dt{dt}>{a}</dt><dd>{b}</dd>' for a, b in rows) + '</dl>'


def row(name: str, right: str = '', mid: str = '', a: str = '', b: str = '', warn: bool = False, det: str = '', href: str = '') -> str:
    """One line of a list: the name and its figure, an optional picture, two grey notes. `det` opens under it; `href` makes the whole
    row a link (only one of the two)."""
    head = (f'<div class="l1"><b>{name}</b><b class="n">{right}</b></div>{mid}'
            + (f'<div class="l3"><span>{a}</span><span{" class=w" if warn else ""}>{b}</span></div>' if a or b else ''))
    if det:
        return f'<div class="row"><details name="r"><summary>{head}</summary>{det}</details></div>'
    if href:
        return f'<a class="row" href="{esc(href)}" target="_self"><div class="s">{head}</div></a>'
    return f'<div class="row"><div class="s">{head}</div></div>'


def tag(side: str) -> str:
    """The Buy or Sell label."""
    return f'<i class="tg {side.lower()}">{side}</i>'


def leg(side: str, name: str, small: str = '', right: str = '') -> str:
    """One side of a deal on its own line: Buy or Sell, who, what kind and how many shares, the amount. With no `name`, that side is not named."""
    if not name:
        return f'<div class="dl no">{tag(side)}<span>{"Buyer" if side == "Buy" else "Seller"} not named</span></div>'
    small = f'<small>{esc(small)}</small>' if small else ''
    return f'<div class="dl">{tag(side)}<span>{esc(name)}{small}</span><b>{right}</b></div>'


def legs(lines: list[str]) -> str:
    return f'<div class="dls">{"".join(lines)}</div>'


def rest(n: int, right: str = '') -> str:
    return f'<div class="dl no"><i></i><span>and {n} more{", " + right if right else ""}</span></div>'


def more(rows: list[str], n: int, what: str = 'more') -> str:
    """The first `n` rows, the rest behind 'Show N more'."""
    rest = rows[n:]
    return ''.join(rows[:n]) + (f'<details class="row mo"><summary>Show {len(rest)} {what}</summary>{"".join(rest)}</details>' if rest else '')


def full(path: str, what: str = 'Every table and filter') -> str:
    """The way to the whole table: nothing the site held is dropped (owner, 27 Dec 2026)."""
    return lnk('/' + path, what, 'Date ranges, sizes, industries and downloads')


# ---- pictures ----------------------------------------------------------------------------------------------------------------

def T(x, y, t, a='start', wt=400, c=I, s=13) -> str:
    return f'<text x="{x:.1f}" y="{y:.1f}" text-anchor="{a}" font-size="{s}" font-weight="{wt}" fill="{c}">{esc(t)}</text>'


def ln(x1, y1, x2, y2, c=L, wd=1) -> str:
    return f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{c}" stroke-width="{wd}"></line>'


def svg(h: int, body: str, label: str, wd: int = 350) -> str:
    return f'<svg viewBox="0 0 {wd} {h}" role="img" aria-label="{esc(label)}" style="display: block; width: 100%; max-width: {round(wd * 1.35)}px; height: auto; font-family: {esc(C["f-text"])}">{body}</svg>'


def ladhead(a: str = 'Cheaper now', m: str = 'They paid', b: str = 'Dearer now') -> str:
    return f'<div class="lh"><span>{a}</span><b>{m}</b><span>{b}</span></div>'


def ladder(v, dom: float = 20, lab: str | None = None) -> str:
    """Ring: what they paid. Dot: the price now. '' when there is no price."""
    v = num(v)
    if v is None:
        return ''
    lab = lab or w.chg(v)
    x = 50 + max(-dom, min(dom, v)) / dom * 47
    right, near = v >= 0, abs(x - 50) < 2.6
    r = '<i class="tk"></i>'
    if near:
        r += '<i class="rg" style="left:50%"></i><i class="dc" style="left:50%"></i>'
        x = 50
    else:
        r += f'<i class="sg" style="left:{min(x, 50):.1f}%;width:{abs(x - 50):.1f}%"></i><i class="rg" style="left:50%"></i><i class="dc" style="left:{x:.1f}%"></i>'
    if len(lab) * 7.3 + 14 > 3.5 * (100 - x if right else x):
        x, right = 50, not right
    r += f'<span style="{f"left:calc({x:.1f}% + 11px)" if right else f"right:calc({100 - x:.1f}% + 11px)"}">{lab}</span>'
    return f'<div class="ld" role="img" aria-label="Price now is {lab} against the price paid">{r}</div>'


def bar(v, dom: float = 100, c: str = W, h: int = 10) -> str:
    v = num(v)
    if v is None:
        return ''
    return f'<div class="br" role="img" aria-label="{v:.1f} of {dom:g}" style="height:{h}px"><i style="width:{max(1, min(1, v / dom) * 100):.1f}%;background:{c}"></i></div>'


def move(a, b, dom: float = 100) -> str:
    """A holder's stake before (ring) and after (dot)."""
    x = lambda p: 2 + max(0, min(dom, p)) / dom * 96  # noqa: E731
    c = B if b > a else W
    return (f'<div class="ld" role="img" aria-label="From {a:.1f}% to {b:.1f}% of the company"><i class="tk" style="left:0;right:0"></i><i class="sg" style="left:{min(x(a), x(b)):.1f}%;'
            f'width:{abs(x(b) - x(a)):.1f}%;background:{c}"></i><i class="rg" style="left:{x(a):.1f}%"></i><i class="dc" style="left:{x(b):.1f}%;background:{c}"></i></div>')


def pair(a, b) -> str:
    """Sales and profit against a year ago."""
    def f(label, v, c):
        v = num(v)
        if v is None:
            return f'<div class="tw"><span>{label}</span><div><b>not known</b></div></div>'
        return f'<div class="tw"><span>{label}</span><div><i style="width:{max(1, min(abs(v), 150) / 150 * 75):.1f}%;background:{c if v >= 0 else W}"></i><b>{w.signed(v)}</b></div></div>'
    return '<div role="img" aria-label="Sales and profit on a year ago">' + f('Sales', a, B2) + f('Profit', b, B) + '</div>'


def divbars(items, fmt=w.cr, lab: str = 'Net') -> str:
    """One centred scale, the name above its bar: bought to the right in blue, sold to the left in orange."""
    items = [(n, float(v)) for n, v in items if num(v) is not None]
    pos, neg = max([v for _, v in items if v > 0] or [0]), max([-v for _, v in items if v < 0] or [0])
    t = (pos + neg) or 1
    z = neg / t * 100
    return (f'<div class="db" role="img" aria-label="{esc(lab)}: ' + ', '.join(f'{esc(n)} {v:+.0f}' for n, v in items) + '">'
            + ''.join(f'<div class="l1"><b>{n}</b><b class="n">{"+" if v > 0 else "–" if v < 0 else ""}{fmt(abs(v))}</b></div><div class="dt2">'
                      + (f'<i style="left:{z if v > 0 else z - abs(v) / t * 100:.1f}%;width:{max(.6, abs(v) / t * 100):.1f}%;background:{B if v > 0 else W}"></i>' if v else '') + f'<u style="left:{min(z, 99.7):.1f}%"></u></div>' for n, v in items) + '</div>')


def columns(items, label: str, fmt=lambda v: w.inr(v), h: int = 150) -> str:
    """Upright bars over time (months, days, quarters): blue above the line, orange below, the figure on each."""
    items = [(n, float(v)) for n, v in items if num(v) is not None]
    if not items:
        return ''
    hi, lo = max(0, max(v for _, v in items)), min(0, min(v for _, v in items))
    n, step = len(items), 350 / max(len(items), 1)
    bw = min(48, step - (2 if n > 14 else 6))
    k = (h - (60 if lo < 0 else 46)) / ((hi - lo) or 1)
    edge = lambda x, t, s: min(max(x, len(t) * s * .3 + 1), 349 - len(t) * s * .3)  # noqa: E731  a label never leaves the picture
    z = 20 + hi * k
    g = ln(0, z, 350, z, G)
    every = 1 if n <= 8 else math.ceil(n / 5)
    show_all = n <= 8
    big = {n - 1} | ({max(range(n), key=lambda i: items[i][1])} if hi > 0 else set()) | ({min(range(n), key=lambda i: items[i][1])} if lo < 0 else set())
    for i, (nm, v) in enumerate(items):
        x, hh = i * step + (step - bw) / 2, max(1, abs(v) * k)
        g += f'<rect x="{x:.1f}" y="{z - hh if v >= 0 else z:.1f}" width="{bw:.1f}" height="{hh:.1f}" rx="{2 if n > 14 else 3}" fill="{(B if i == n - 1 or n > 8 else B2) if v >= 0 else W}"></rect>'
        if show_all or i in big:
            # a deeper bar beside a shorter one would run through its figure: that figure goes above the line
            beside = [items[j][1] for j in (i - 1, i + 1) if 0 <= j < n]
            up = v < 0 and not show_all and min(beside, default=0) < v and max(beside, default=0) <= 0
            g += T(edge(x + bw / 2, fmt(v), 13), z - hh - 5 if v >= 0 else z - 5 if up else z + hh + 13, fmt(v), 'middle', 600, s=12 if n > 6 else 13)
        if i % every == 0:
            g += T(edge(x + bw / 2, str(nm), 12), h - 2, nm, 'middle', 400, M, 12)
    return svg(h, g, f'{label}: ' + ', '.join(f'{nm} {v:,.0f}' for nm, v in items[-12:]))


OWN = [('Promoter', 'Owners', 'p-blue'), ('Mutual funds', 'Mutual funds', 'p-blue2'), ('FPI', 'Foreign funds', 'p-navy'), ('Insurance', 'Insurers', 'p-blue3'), ('Other DII', 'Other Indian funds', 'p-blue4'),
       ('Retail', 'Small holders', 'p-grey2'), ('Others', 'Others', 'p-grey3')]


def stack(items) -> str:
    """One bar cut into its parts, each named with its figure. items: (name, value, token)."""
    items = [(n, v, C[c]) for n, v, c in items if num(v) and v > 0]
    return ('<div class="stk" role="img" aria-label="' + ', '.join(f'{esc(n)} {v:.1f}%' for n, v, _ in items) + '">' + ''.join(f'<i style="flex:{v:.2f} 0 0;background:{c}"></i>' for _, v, c in items)
            + '</div><div class="lg2">' + ''.join(f'<span><i style="background:{c}"></i>{esc(n)}<b>{v:.1f}%</b></span>' for n, v, c in items) + '</div>')


def houses(up: int, down: int, total: int) -> str:
    """One bar a fund house: tall blue bought, short orange sold, a dot for the rest."""
    total = max(total, up + down, 1)
    s = 350 / total
    b = ''.join(f'<rect x="{i * s:.1f}" y="{0 if i < up else 11 if i >= total - down else 19}" width="{s * .75:.1f}" height="{22 if i < up else 11 if i >= total - down else 3}" rx="1.5" '
                f'fill="{B if i < up else W if i >= total - down else C["p-grey2"]}"></rect>' for i in range(total))
    return svg(23, b, f'{up} fund houses bought, {down} sold, of {total}')


def six(checks: dict) -> str:
    """The six words (week.CHECKS) and how they are judged."""
    col = {2: B, 1: I, 0: W, None: M}
    return ('<div class="wd">' + ''.join(f'<div><span>{n}</span><b style="color:{col[v]}">{week.WORDS[v]}</b></div>' for n, v in w.words(checks))
            + f'</div><details class="ru"><summary>How we judge these</summary><p class="sm">{week.RULE}</p></details>')


def price(dates, closes, marks, extra: str = '', days: int = 370) -> str:
    """The year's price with owners' buys (up triangle) and sales (down) on the day each was made public."""
    px = pd.DataFrame({'d': pd.to_datetime(dates), 'v': pd.to_numeric(pd.Series(list(closes)), errors='coerce').to_numpy()}).dropna()
    px = px[px['d'] > px['d'].max() - pd.Timedelta(days=days)] if len(px) else px
    if len(px) < 5:
        return '<p class="t">No price history for this stock in our files.</p>'
    t, v = [x.toordinal() for x in px['d']], px['v'].tolist()
    a, b, lo, hi = t[0], t[-1], min(v), max(v)
    pad = ((hi - lo) or hi * .1 or 1) * .12
    lo, hi = lo - pad, hi + pad
    X, Y = lambda q: 44 + (q - a) / ((b - a) or 1) * 298, lambda p: 150 - (p - lo) / (hi - lo) * 140
    step = (hi - lo) / 4.5
    m = 10 ** math.floor(math.log10(step))
    step = next((k * m for k in (1, 2, 2.5, 5, 10) if k * m >= step), 10 * m)
    g, q = '', math.ceil(lo / step) * step
    while q <= hi:
        g += ln(44, Y(q), 350, Y(q)) + T(0, Y(q) + 4, f'{q:,.0f}' if step >= 1 else f'{q:,.1f}', 'start', 400, M)
        q += step
    g += f'<polyline fill="none" stroke="{I}" stroke-width="1.5" stroke-linejoin="round" points="' + ' '.join(f'{X(x):.1f},{Y(p):.1f}' for x, p in zip(t, v)) + '"></polyline>'
    for day_, side in sorted({(pd.Timestamp(d).toordinal(), s) for d, s in marks if pd.notna(d)}):
        if not a <= day_ <= b + 4:
            continue
        x, y = min(X(day_), 344), Y(v[min(range(len(t)), key=lambda i: abs(t[i] - day_))])
        g += (f'<path d="M{x - 6:.1f} {y + 17:.1f}h12l-6 -11z" fill="{B}" stroke="{C["bg"]}"></path>' if side == 'BUY' else
              f'<path d="M{x - 6:.1f} {y - 17:.1f}h12l-6 11z" fill="{W}" stroke="{C["bg"]}"></path>')
    g += T(44, 172, f'{px["d"].iloc[0]:%b %Y}', 'start', 400, M) + T(350, 172, f'{px["d"].iloc[-1]:%b %Y}', 'end', 400, M)
    return svg(178, g, f'Price from {v[0]:,.0f} to {v[-1]:,.0f}, with owner buys and sales marked') + f'<p class="sm">Up triangle: owners or officers bought. Down triangle: they sold. {extra}</p>'


# ---- a list with chips, a search box, filters and a download ---------------------------------------------------------------

STEP = 20


def listing(key: str, chips: list[tuple], df: pd.DataFrame, ph: str, meta: dict | None = None, first: int = 8, csv: str = '', head: str = '') -> None:
    """The design's look-up list. `chips`: (word, tag, note). `df`: tag, name, right and, where there, mid, a, b, warn, det, href, isin,
    date, and any plain column named in `df.attrs['csv']`, which is what the download holds. `meta`: isin -> (size, sector), for the
    filters. Only this block reruns when a chip or a letter changes."""
    @st.fragment
    def draw():
        tags = [c for c in chips if (df['tag'] == c[1]).any()] if len(df) else []
        if not tags:
            show('<p class="t">Nothing in this period.</p>')
            return
        labels = {c[0]: c for c in tags}
        pick = (st.pills('Show', list(labels), default=next(iter(labels)), key=f'{key}_chip', label_visibility='collapsed') if len(labels) > 1 else next(iter(labels))) or next(iter(labels))
        q = st.text_input(ph, key=f'{key}_q', placeholder=ph, label_visibility='collapsed').strip().lower() if len(df) > first else ''
        x = df if q else df[df['tag'] == labels[pick][1]]
        if q:
            hay = (x['name'].astype(str) + ' ' + (x['a'].astype(str) if 'a' in x else '') + ' ' + (x['b'].astype(str) if 'b' in x else '') + ' ' + (x['sym'].astype(str) if 'sym' in x else '')).str.lower()
            for k in ('Who', 'Bought by', 'Sold by'):   # the people in a row, all of them
                hay = hay + (' ' + x[k].fillna('').astype(str).str.lower() if k in x else '')
            x = x[hay.str.contains(q, regex=False)]
        if len(df) > 2 * first and (('isin' in df and meta) or 'date' in df):
            x = _narrow(key, x, meta)
        n = st.session_state.get(f'{key}_n', first)
        text = [c for c in ('name', 'right', 'mid', 'a', 'b', 'warn', 'det', 'href') if c in x]
        x = x.assign(**{c: x[c].astype(object).where(x[c].notna(), '') for c in text})   # a blank is nothing, not 'nan'
        tail = f'{len(x):,} found' if q else labels[pick][2]
        show((f'<p class="sm" aria-live="polite" style="margin: 8px 0">{tail}</p>' if tail else '') + (head if 'mid' in x and x['mid'].astype(bool).any() else '')   # the heading reads the pictures under it
             + (''.join(row(r['name'], r.get('right') or '', r.get('mid') or '', r.get('a') or '', r.get('b') or '', bool(r.get('warn')), r.get('det') or '', r.get('href') or '')
                        for r in x.head(n).to_dict('records')) or '<p class="t">None match.</p>'))
        if len(x) > n and st.button(f'Show {STEP} more of {len(x) - n:,}' if len(x) - n > STEP else f'Show the other {len(x) - n}' if len(x) - n > 1 else 'Show one more', key=f'{key}_more'):
            st.session_state[f'{key}_n'] = n + STEP
            st.rerun(scope='fragment')
        cols = [c for c in df.attrs.get('csv', []) if c in df]
        if cols and len(x):
            st.download_button('Download this list', x[cols].to_csv(index=False).encode('utf-8-sig'), f'{csv or key}.csv', 'text/csv', key=f'{key}_csv')
    draw()


def _narrow(key: str, x: pd.DataFrame, meta: dict | None) -> pd.DataFrame:
    """Size, sector and dates, folded away until wanted."""
    with st.expander('Narrow by size, sector or date'):
        if meta and 'isin' in x:
            size = x['isin'].map(lambda i: (meta.get(i) or ('', ''))[0])
            sector = x['isin'].map(lambda i: (meta.get(i) or ('', ''))[1])
            s = st.pills('Company size', ['Large', 'Mid', 'Small', 'Micro'], selection_mode='multi', key=f'{key}_size')
            opts = sorted(v for v in sector.dropna().unique() if v)
            c = st.selectbox('Sector', opts, index=None, placeholder='Every sector', key=f'{key}_sector')
            if s:
                x = x[size.reindex(x.index).isin(s)]
            if c:
                x = x[sector.reindex(x.index).eq(c)]
        if 'date' in x and x['date'].notna().any():
            d = pd.to_datetime(x['date'], errors='coerce')
            lo, hi = d.min().date(), d.max().date()
            # a box for each span: one box for all kept the first list's week, and "30 days" showed 7 (1 Jan 2027). Untouched, it takes nothing out
            r = st.date_input('Dates', (lo, hi), min_value=lo, max_value=hi, format='DD/MM/YYYY', key=f'{key}_dates_{lo}_{hi}') if hi > lo else None
            if isinstance(r, (tuple, list)) and len(r) == 2 and tuple(r) != (lo, hi):
                x = x[(d >= pd.Timestamp(r[0])) & (d < pd.Timestamp(r[1]) + pd.Timedelta(days=1))]
    return x
