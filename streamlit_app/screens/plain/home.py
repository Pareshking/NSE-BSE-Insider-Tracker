"""This week: the page the site opens with. One case first, the others worth a look, what to be careful with, the next dates."""
from __future__ import annotations

from screens import facts
from screens.plain import common as c
from ui import plain as p

from insiders_clean import plain_words as w

N = {0: 'none', 1: 'one', 2: 'two', 3: 'three', 4: 'four', 5: 'five', 6: 'six'}


def paid(f: dict) -> str:
    return p.ladhead('Cheaper now', f'They paid {w.rs(f["paid"])}', 'Dearer now') + p.ladder(f['move']) if f.get('paid') and c.num(f.get('move')) is not None else ''


def first(f: dict) -> str:
    bad, ask = w.bad(f), w.ask(f)
    said = [w.bought(f) + '.']
    if w.funds_said(f):
        said.append('Funds: ' + w.low(w.funds_said(f)))
    if w.business(f):
        said.append(w.business(f))
    return (f'<div class="l1 xl" style="margin-top: 18px"><b>{p.esc(f["name"])}</b><b class="n">{w.rs(f.get("close"))}</b></div><p class="t" style="margin-bottom: 10px">{p.esc(" ".join(said))}</p>'
            + paid(f) + '<div style="height: 10px"></div>' + p.grid([('Against', p.esc(' '.join(t for _, t in bad[:3])) or 'Nothing in our files.'), ('Check first', p.esc(ask[0]))])
            + p.btn(p.co(f['symbol']), 'Open ' + p.esc(f['name'])))


def case(f: dict) -> str:
    good, bad = w.good(f), w.bad(f)
    det = p.grid([('For', p.esc(' '.join(t for _, t in good[:2])) or 'Nothing beyond the buying.'), ('Against', p.esc(' '.join(t for _, t in bad[:2])) or 'Nothing in our files.'), ('Check first', p.esc(w.ask(f)[0]))])
    return p.row(p.esc(f['name']), f'{w.pct(f.get("pct"))} bought', p.ladder(f.get('move')), p.esc(f'{f["money"]}, {w.span(f.get("trade_from"), f.get("trade_to"))}'), p.esc(w.head(f)), True,
                 det + (p.btn(p.co(f['symbol']), 'Open ' + p.esc(f['name'])) if f.get('symbol') else ''))


def care(x: dict) -> str:
    big = p.esc(x['big'])
    body = p.bar(x['share']) + f'<p class="t">{p.esc(x["text"])}</p>'
    return p.row(p.esc(x['name']), f'<span class="w">{big}</span>', body, det=p.grid([('Check next', p.esc(x['check']))]) + (p.btn(p.co(x['symbol']), 'Open ' + p.esc(x['name'])) if x.get('symbol') else ''))


def fold(title: str, pairs) -> str:
    return f'<details class="row"><summary><div class="l1"><b>{title}</b><span style="color: {p.M}">Show</span></div></summary>{p.grid(pairs, one=True)}</details>' if pairs else ''


def link(f: dict) -> str:
    return f'<a href="{p.co(f["symbol"])}" target="_self">{p.esc(f["name"])}</a>' if f.get('symbol') else p.esc(f['name'])


def headline(x: dict) -> str:
    n = len(x['look'])
    if x['first']:
        return 'One case stands out this week' + (f', and {N.get(n, n)} {"is" if n == 1 else "are"} worth a look' if n else '')
    return f'No case stands out this week. {w.cap(N.get(n, str(n)))} {"is" if n == 1 else "are"} worth a look' if n else 'Nothing is strong enough this week'


def render():
    ctx = c.ready()
    if ctx is None:
        return
    x = facts.this_week(ctx)
    ah = c.ahead(ctx, c.key(ctx))
    with p.page():
        p.show(p.h1(headline(x), f'Made public {w.span(x["from"], x["to"])}. Reasons to read, not advice to buy.'))
        left, right = p.two()
        with left:
            body = first(x['first']) if x['first'] else ''
            if x['look']:
                body += p.h2('Also worth a look' if x['first'] else 'Worth a look', 'Tap a company for the case for and against.') + p.ladhead() + ''.join(case(f) for f in x['look'])
            if not x['first'] and not x['look']:
                body += f'<p class="t">{w.count(x["counted"], "company", "companies")} had owners, directors or officers buying. None was strong on enough of our six questions, so we name none.</p>'
            n = len(x['weak'])
            body += fold(f'{w.count(n, "weaker case")}' + (f' of {x["weak_all"]}, the strongest first' if x.get('weak_all', n) > n else ''), [(link(f), p.esc(f'{w.bought(f)}. But {"; ".join(f["weak"])}.')) for f in x['weak']]) if n else ''
            body += '<details class="row mo"><summary>How we choose</summary><p class="sm" style="margin: 0 0 12px">Every company whose owners, directors or officers put in a real sum this week gets six questions, 12 points in all. '\
                    f'8 points and no serious warning puts it here. This way of choosing is not a tested forecast.</p><p class="sm" style="margin: 0 0 12px">{p.week.RULE}</p></details>'
            p.show(body)
        with right:
            care_ = x['careful']
            body = p.h2('Be careful with these', 'If you own one, check it today.') + ''.join(care(r) for r in care_[:6]) if care_ else p.h2('Be careful with these') + '<p class="t">Nothing new crossed our lines this week.</p>'
            body += fold(f'{w.count(len(care_) - 6, "more", "more")}', [(link(r), p.esc(f'{r["big"]} {r["text"]}')) for r in care_[6:]]) if len(care_) > 6 else ''
            if len(ah):
                big = ah[(ah['kind'] == 'lock') & ah['pct'].notna() & ~ah['owners'].eq(True)]
                r = big.loc[big['pct'].idxmax()] if len(big) else ah.iloc[0]
                body += p.h2('Next dates') + c.ribbon(ctx, ah) + p.lnk('/dates', f'{r["name"]}, {w.day(r["date"])}', f'See all {len(ah)} dates')
            body += p.lnk('/evidence', 'All the evidence', 'Every buyer, seller, warning and result we hold')
            p.show(body)
