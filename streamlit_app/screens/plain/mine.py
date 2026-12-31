"""My stocks: the owner's own list, worst news first, and the search for any company, person or fund. The list lives in the browser
(localStorage); the site never stores it, and the repo is public. An address with ?watch=AAA,BBB or the app's own secret still works."""
from __future__ import annotations

import os

import streamlit as st
from screens import facts
from screens.more_pages import _watch_symbols
from screens.plain import common as c
from screens.search import search_options
from ui import plain as p

from insiders_clean import plain_words as w

MAX = 40
JS = """
export default function (component) {
  const { data, setStateValue } = component;
  const K = 'insiders_mine';
  try {
    if (data && Array.isArray(data.save)) { localStorage.setItem(K, JSON.stringify(data.save)); return; }
    const got = JSON.parse(localStorage.getItem(K) || '[]');
    const have = (data && data.have) || [];
    if (Array.isArray(got) && got.length && JSON.stringify(got) !== JSON.stringify(have)) setStateValue('mine', got);
  } catch (e) { /* a browser that keeps nothing: the list lasts this visit */ }
}
"""
_store = st.components.v2.component('insiders_mine', js=JS, isolate_styles=False)
LAB = {'w': ('Be careful', 'W'), 'g': ('Good news', 'B'), 'n': ('Nothing new', 'M')}


def _clean(xs) -> list[str]:
    return list(dict.fromkeys(str(s).strip().upper()[:20] for s in (xs or []) if str(s).strip()))[:MAX]


def load() -> list[str]:
    """The list: this visit's, else the browser's, else the address or the secret."""
    ss = st.session_state
    got = None
    if not os.environ.get('INSIDERS_NO_INAPP_LINKS'):
        with st.container(key='minehook'):
            got = getattr(_store(key='insiders_mine', data={'save': ss.get('_mine') if ss.get('_mine_set') else None, 'have': []}, default={'mine': []}, on_mine_change=lambda: None), 'mine', None)
    if ss.get('_mine_set'):
        return ss['_mine']
    return _clean(_watch_symbols() or got)


def save(xs) -> None:
    st.session_state['_mine'], st.session_state['_mine_set'] = _clean(xs), True


def toggle(sym: str, have: list[str]) -> None:
    save([x for x in have if x != sym] if sym in have else [sym] + have)


def button(sym: str) -> None:
    """On a company's page."""
    have = load()
    sym = str(sym).upper()
    st.button('Remove from my stocks' if sym in have else 'Add to my stocks', key='mine_toggle', on_click=toggle, args=(sym, have))


def _found(have: list[str], ctx) -> None:
    options, targets = search_options(ctx)
    pick = st.selectbox('Find a company, a person or a fund', options, index=None, placeholder='Company, code, person or fund', key='find_any')
    if not pick:
        return
    kind, k = targets[pick]
    nm = pick.split(' · ')[1 if kind == 'entity' else 0]
    if kind == 'entity':
        p.show(p.lnk(f'/entity?id={k}', p.esc(w.person(nm)), 'Everything this person or fund bought and sold'))
        return
    p.show(p.lnk(p.co(k), p.esc(nm), 'Open the company page'))
    st.button('Remove from my stocks' if k.upper() in have else f'Add {nm} to my stocks', key='find_add', on_click=toggle, args=(k.upper(), have))


def render():
    ctx = c.ready()
    if ctx is None:
        return
    with p.page():
        have = load()
        got, miss = [], []
        for s in have:
            i = facts.symbol_isin(ctx, s)
            got.append((s, facts.one(ctx, i))) if i else miss.append(s)
        said = sorted(((s, f, w.mine(f)) for s, f in got), key=lambda x: 'wng'.index(x[2][0]))
        n, bad = len(said), sum(x[2][0] == 'w' for x in said)
        head = ('Add the stocks you own' if not have else 'None of your stocks is in our data' if not n else 'Your one stock needs a look' if n == bad == 1 else f'{w.count(bad, "")} of your {n} stocks need{"s" if bad == 1 else ""} a look'.replace('  ', ' ') if bad else f'Nothing urgent in your {n} stock{"s" * (n != 1)}')
        left, right = p.two()
        with left:
            p.show(p.h1(head, 'Worst first. Your list stays in this browser; we never store it.'))
            _found(have, ctx)
        with right:
            for s, f, (t, a, b) in said:
                word, col = LAB[t]
                p.show(f'<div class="row"><div class="s"><div class="l1"><b><a href="{p.co(f["symbol"] or s)}" target="_self">{p.esc(f["name"])}</a></b><b class="n" style="color: {getattr(p, col)}; font-size: 13px">{word}</b></div>'
                       f'<p class="t">{p.esc(a)}</p><div class="l3"><span>{p.esc(b or "")}</span></div><a class="rowlink" href="{p.co(f["symbol"] or s)}" target="_self">Open</a></div></div>')
            if miss:
                p.show(p.note(f'Not in our data: {p.esc(", ".join(miss))}.'))
            if have:
                names = {s: f['name'] for s, f in got}
                gone = st.pills('Take one off the list', have, format_func=lambda s: names.get(s, s), key='mine_off')
                if gone:
                    st.button(f'Remove {names.get(gone, gone)}', key='mine_del', on_click=lambda: (save([x for x in have if x != gone]), st.session_state.pop('mine_off', None)))
            else:
                p.show(p.h2('What you will see here') + '<p class="t">For each stock: who bought or sold, what funds did, pledges, shares coming free, and whether profit fell. The worst news is on top.</p>')
