"""The redesign's shared components (28 Nov 2026; owner: "complete website redesign page by page ... our own theme file and
common elements across the pages"; docs/DESIGN_V4.md, docs/BENCHMARK_TIPSHEET.md).

Every page rebuilt on the redesign draws its head, reading strip, question sections, chart blocks, tables, chips and
related-page links with these and nothing page-specific. Looks live in ui/v4.css and read only the tokens of ui/theme.py;
nothing here names a colour. The builders return HTML (testable without Streamlit); the functions without the `_html`
ending write it with st.html. Pages not yet rebuilt keep ui/ds.py, ui/kit.py and screens/proto.py until they move.
"""
from __future__ import annotations

import io
import re

import pandas as pd
import streamlit as st

from ui.kit import esc

# Section hues (ui/v4.css): not the buy, sell or warn colours, which only ever mean a sign or "look at this".
SECTIONS = ('funds', 'foreign', 'deals', 'stakes')

# Downloads (owner, 28 Nov 2026: "add CSV on every table now"). Held off at first because the sources' terms were not known; then
# read as far as they could be (docs/DESIGN_V4.md) and the owner decided to use every source's data and take responsibility
# ("don't worry about any portal and use it, I will take care"; "no limits for any websites"). ON, for every source. The set below
# is an empty hook: a source named in it is refused a download whatever the flag says.
CSV_DOWNLOADS = True
NO_DOWNLOAD_SOURCES: frozenset = frozenset()
LONG_VALUE = 14   # characters: a tile value longer than this is drawn as text, not as a numeral


def _sec(sec: str) -> str:
    return f' data-sec="{esc(sec, quote=True)}"' if sec in SECTIONS else ''


# ---- Page head -------------------------------------------------------------------------------------------------------

def head_html(section: str, headline_html: str, dek: str = '', meta_html: str = '', sec: str = '', eyebrow_html: str = '',
              tone: str = '', lead_html: str = '') -> str:
    """Eyebrow (the section's dot and name), the news as a large serif line (numbers in <b>), a dek of at most one
    sentence or two, then who it is for and the data date (`meta_html`, trusted). `eyebrow_html` (trusted) replaces the escaped
    `section`; with neither, the page has no eyebrow (a page that is only named, not a news line). `tone` ('up', 'down', 'warn' or 'flat') puts
    a bar of that sign's colour beside the headline, for a verdict (the company page); it carries a sign, never decoration. `lead_html` (trusted) sits between the eyebrow and the
    headline: a company's name and quote above its verdict."""
    eyebrow = eyebrow_html or esc(section)
    tone_attr = f' data-tone="{esc(tone, quote=True)}"' if tone in ('up', 'down', 'warn', 'flat') else ''
    return (f'<div class="v4-head v4-wrap"{_sec(sec)}{tone_attr}>' + (f'<div class="v4-eyebrow"><i></i>{eyebrow}</div>' if eyebrow else '')
            + lead_html + f'<h1>{headline_html}</h1>' + (f'<p class="v4-dek">{esc(dek)}</p>' if dek else '')
            + (f'<p class="v4-meta">{meta_html}</p>' if meta_html else '') + '</div>')


def head(section: str, headline_html: str, dek: str = '', meta_html: str = '', sec: str = '') -> None:
    st.html(head_html(section, headline_html, dek, meta_html, sec))


# ---- Reading strip ---------------------------------------------------------------------------------------------------

def tiles_html(cells: list[tuple]) -> str:
    """(label, value, context[, tone[, href]]) per tile; tone 'up' or 'down' colours the numeral for its sign only; an href makes the
    tile a link. The context
    line carries the prior period or the usual range wherever the data has one."""
    out = []
    for c in cells:
        tone = c[3] if len(c) > 3 and c[3] in ('up', 'down') else ''
        txt = ' txt' if len(str(c[1])) > LONG_VALUE else ''   # a name or a phrase is not a numeral: smaller type
        inner = (f'<div class="l">{esc(c[0])}</div><div class="n {tone}{txt}">{esc(str(c[1]))}</div>'
                 f'<div class="s">{esc(c[2])}</div>')
        href = c[4] if len(c) > 4 else ''
        out.append(f'<a class="v4-tile" href="{esc(href, quote=True)}" target="_self">{inner}</a>' if href else f'<div class="v4-tile">{inner}</div>')
    return '<div class="v4-tiles">' + ''.join(out) + '</div>'


def tiles(cells: list[tuple]) -> None:
    st.html(tiles_html(cells))


# ---- KPI grid (a tile that carries its change, a sparkline and its evidence status) -------------------------------------

def kpi_html(label: str, value_html: str, tone: str, sub_html: str, delta_html: str = '', spark_html: str = '',
             evidence: tuple[str, str] = ('', ''), href: str = '') -> str:
    """One reading: the label, a serif numeral (`tone` 'up' or 'down' colours it for its sign only), the line under it, the change
    against the period before, a sparkline, and the evidence status in quiet type (`evidence`: (text, tone 'up'|'dn'|''), the
    rule of docs/PRODUCT.md). `value_html`, `sub_html`, `delta_html` and `spark_html` are trusted HTML built by the caller."""
    tone = tone if tone in ('up', 'down') else ''
    ev_text, ev_tone = evidence
    foot = ((spark_html or '') + (f'<span class="ev {esc(ev_tone)}">{esc(ev_text)}</span>' if ev_text else ''))
    inner = (f'<div class="l">{esc(label)}</div><div class="n {tone}">{value_html}</div><div class="s">{sub_html}</div>{delta_html}'
             + (f'<div class="f">{foot}</div>' if foot else ''))
    if href:
        return f'<a class="v4-kpi" href="{esc(href, quote=True)}" target="_self">{inner}</a>'
    return f'<div class="v4-kpi">{inner}</div>'


def kpi_missing_html(label: str, why: str) -> str:
    """A reading the data does not have yet: a dash and the reason, never a zero."""
    return f'<div class="v4-kpi missing"><div class="l">{esc(label)}</div><div class="n">—</div><div class="s">{esc(why)}</div></div>'


def kpis_html(cards: list[str]) -> str:
    return '<div class="v4-kpis">' + ''.join(cards) + '</div>'


def kpis(cards: list[str]) -> None:
    st.html(kpis_html(cards))


# ---- Navigation inside the page and between pages --------------------------------------------------------------------

def jump_html(items: list[tuple[str, str]]) -> str:
    """"On this page": (anchor, label) pairs."""
    return ('<nav class="v4-jump"><span>On this page</span>'
            + ''.join(f'<a href="#{esc(a, quote=True)}">{esc(t)}</a>' for a, t in items) + '</nav>')


def jump(items: list[tuple[str, str]]) -> None:
    st.html(jump_html(items))


def deeper_html(items: list[tuple[str, str, str]], sec: str = '') -> str:
    """"Go deeper": (path, title, one line) per related page."""
    return (f'<div class="v4-deeper v4-wrap"{_sec(sec)}><p>Go deeper</p>'
            + ''.join(f'<a href="/{esc(p, quote=True)}" target="_self"><b>{esc(t)}</b><span>{esc(d)}</span></a>' for p, t, d in items)
            + '</div>')


def deeper(items: list[tuple[str, str, str]], sec: str = '') -> None:
    st.html(deeper_html(items, sec))


# ---- Footer ----------------------------------------------------------------------------------------------------------

def footer_html(links: list[tuple[str, str]], note: str = '') -> str:
    """The page foot: (path, label) links in one row, then one quiet line (what the data is, and that it is not advice). A div, not a
    <footer>: the stylesheet hides Streamlit's own footer element."""
    return ('<div class="v4-foot v4-wrap" role="contentinfo"><nav>' + ''.join(f'<a href="/{esc(p, quote=True)}" target="_self">{esc(t)}</a>' for p, t in links)
            + '</nav>' + (f'<p>{esc(note)}</p>' if note else '') + '</div>')


def footer(links: list[tuple[str, str]], note: str = '') -> None:
    st.html(footer_html(links, note))


# ---- Short text first, the rest one click away ----------------------------------------------------------------------------
# (owner, 28 Nov 2026: "do you need such long sentences?"): a note shows its first sentence or two, at most `limit` words, and the
# rest sits in a "More" disclosure, so a page reads at a glance and the detail is still there.

_SENT = re.compile(r'(?<=[.!?])\s+(?=[A-Z0-9"\u201c(<])')
_TAGS = re.compile(r'<[^>]+>')
NOTE_WORDS = 28


def split_more(text: str, limit: int = NOTE_WORDS) -> tuple[str, str]:
    """(shown, rest): whole sentences up to `limit` words, never fewer than the first; rest is '' when it all fits. `text` may carry
    inline tags (<b>, <a>), which are not counted."""
    parts = _SENT.split(str(text).strip())
    shown, words, i = [parts[0]], len(_TAGS.sub('', parts[0]).split()), 1
    while i < len(parts):
        w = len(_TAGS.sub('', parts[i]).split())
        if words + w > limit:
            break
        shown.append(parts[i])
        words, i = words + w, i + 1
    return ' '.join(shown), ' '.join(parts[i:])


def note_html(text_html: str, cls: str = 'v4-why', limit: int = NOTE_WORDS, label: str = 'More') -> str:
    """A quiet note: its first sentences, then the rest under a "More" disclosure. `text_html` is trusted (escaped by the caller)."""
    head_, rest = split_more(text_html, limit)
    out = f'<p class="{esc(cls)}">{head_}</p>'
    if rest:
        out += f'<details class="v4-more"><summary>{esc(label)}</summary><p class="{esc(cls)}">{rest}</p></details>'
    return out


_FOOT = re.compile(r'^\s*<p class="dt-foot">(.*)</p>\s*$', re.S)


def foot_html(body: str) -> str:
    """A page footnote (`<p class="dt-foot">...</p>`, trusted) cut the same way: the first sentences, the rest under "More".
    Anything that is not such a paragraph (a link line, a count) is left as it is."""
    m = _FOOT.match(body)
    if not m or len(_TAGS.sub('', m.group(1)).split()) <= 22:
        return body
    return note_html(m.group(1), cls='dt-foot', limit=22)


def foot(body: str) -> None:
    st.html(foot_html(body))


# ---- Question section ------------------------------------------------------------------------------------------------

def question_html(question: str, answer_html: str, why: str = '', anchor: str = '') -> str:
    """The question as a heading, the answer under it (trusted HTML, names escaped by the caller), then why and how in small type."""
    return (f'<h2 class="v4-q" id="{esc(anchor, quote=True)}">{esc(question)}</h2><p class="v4-a">{answer_html}</p>'
            + (note_html(esc(why)) if why else ''))


def question(question_: str, answer_html: str, why: str = '', anchor: str = '') -> None:
    st.html(question_html(question_, answer_html, why, anchor))


# ---- Table, chip, chart block ----------------------------------------------------------------------------------------

def table_html(cols: list[tuple[str, str, str]], rows: list[dict], empty: str = '') -> str:
    """cols: (key, label, align 'l'|'r'); cell values are trusted HTML built by the caller. Markup shared with the tables not
    yet moved (classes dt-wrap, dt), so both look the same until the table styles move into v4.css."""
    if not rows and empty:
        return f'<p class="dt-empty">{esc(empty)}</p>'
    head_ = ''.join(f'<th class="{a}">{esc(lbl)}</th>' for _, lbl, a in cols)
    body = ''.join('<tr>' + ''.join(f'<td class="{a}">{r.get(k, "") or ""}</td>' for k, _, a in cols) + '</tr>' for r in rows)
    return f'<div class="dt-wrap"><table class="dt"><thead><tr>{head_}</tr></thead><tbody>{body}</tbody></table></div>'


def table(cols: list[tuple[str, str, str]], rows: list[dict], empty: str = '') -> None:
    st.html(table_html(cols, rows, empty))


def chip(text: str, tone: str = '') -> str:
    return f'<span class="dt-chip {esc(tone)}">{esc(text)}</span>'


def block_html(title: str, what: str = '', read: str = '', source: str = '') -> tuple[str, str]:
    """(opening, closing) HTML around a chart or table drawn between them: a title, "what it is" above, "how to read it" and the
    source below. A chart carries its own table or CSV where the page offers them (`csv_button`)."""
    top = f'<div class="v4-cb"><h3>{esc(title)}</h3>' + (f'<p class="what">{esc(what)}</p>' if what else '') + '</div>'
    bottom = ((f'<p class="read"><b>How to read it.</b> {esc(read)}</p>' if read else '')
              + (f'<p class="v4-src">Source: {esc(source)}</p>' if source else ''))
    return top, bottom


# ---- Sections the benchmark builds every page from (28 Nov 2026: "when the page redesign comes, have those sections ready") --------
# A stat that carries its context, a chart block with its caption pair and controls, a key date, an empty state with its reason, a
# usual-range band, a workings block, a heatmap and tabs with counts. Pure builders (testable); a page assembles them, never draws its own.

def range_status(history: list[float], current: float, unit: str = 'days', low: float = 0.10, high: float = 0.90) -> tuple[str, str]:
    """Where `current` sits against `history` (the earlier values, current not included): (words, tone). Honest about a short history:
    under 8 points it says so and places nothing. Tone is 'up'/'down' only for a record, never for "inside"."""
    h = sorted(float(x) for x in history if x is not None and x == x)
    n = len(h)
    if current is None or current != current:
        return ('no value', '')
    if n < 8:
        return (f'too little history to place ({n} {unit} held)', '')
    if current >= h[-1]:
        return (f'highest in the {n} {unit} held', 'up')
    if current <= h[0]:
        return (f'lowest in the {n} {unit} held', 'down')
    lo, hi = h[int(low * (n - 1))], h[int(round(high * (n - 1)))]
    if current > hi:
        return ('above its usual range', '')
    if current < lo:
        return ('below its usual range', '')
    return ('inside its usual range', '')


def stat_html(label: str, value_html: str, tone: str = '', prior: tuple[str, str] | None = None, status: tuple[str, str] | None = None,
              why_no_context: str = '', spark_html: str = '', href: str = '') -> str:
    """A tile that is never a bare number (benchmark principle 2): the figure, the same figure for the period before (`prior` =
    (period label, value)), and its place in its usual range (`status`, from `range_status`). With neither, `why_no_context` must say why,
    and the tile shows that line, so a missing comparison is stated, never silent."""
    if not (prior or status) and not why_no_context:
        raise ValueError('a stat needs a prior period, a usual-range status, or the reason it has neither')
    sub = (f'{esc(prior[0])}: <b>{esc(prior[1])}</b>' if prior else esc(why_no_context))
    return kpi_html(label, value_html, tone, sub, '', spark_html, status or ('', ''), href)


def key_date_html(label: str, date_text: str, days_to: int | None, context: str = '', href: str = '') -> str:
    """A calendar tile: what, when, and how far ("in 3 days", "today", "2 days ago")."""
    when = ('' if days_to is None else 'today' if days_to == 0 else f'in {days_to} day{"s" * (days_to != 1)}' if days_to > 0
            else f'{-days_to} day{"s" * (days_to != -1)} ago')
    inner = (f'<div class="l">{esc(label)}</div><div class="n txt">{esc(date_text)}</div><div class="s">{esc(when)}'
             + (f' · {esc(context)}' if context else '') + '</div>')
    return (f'<a class="v4-tile" href="{esc(href, quote=True)}" target="_self">{inner}</a>' if href else f'<div class="v4-tile">{inner}</div>')


def empty_html(what: str, why: str, next_step: str = '') -> str:
    """No data: what is missing and why, never a blank or a zero (rule 7)."""
    return (f'<div class="v4-empty"><b>{esc(what)}</b><span>{esc(why)}</span>' + (f'<span class="next">{esc(next_step)}</span>' if next_step else '') + '</div>')


def band_html(value: float, lo: float, hi: float, usual: tuple[float, float] | None = None, fmt: str = '{:,.1f}', label: str = '') -> str:
    """A value on a lo..hi line, with its usual range shaded (the benchmark's band under a flow figure and its pledge bands)."""
    span = (hi - lo) or 1.0
    pos = max(0.0, min(100.0, (value - lo) / span * 100))
    shade = ''
    if usual:
        a, b = (max(0.0, min(100.0, (u - lo) / span * 100)) for u in usual)
        shade = f'<i class="usual" style="left:{a:.1f}%;width:{max(b - a, 0):.1f}%"></i>'
    return (f'<div class="v4-band" role="img" aria-label="{esc(label or "value in its range")}: {esc(fmt.format(value))}, range {esc(fmt.format(lo))} to '
            f'{esc(fmt.format(hi))}">{shade}<b style="left:{pos:.1f}%"></b><span class="lo">{esc(fmt.format(lo))}</span>'
            f'<span class="hi">{esc(fmt.format(hi))}</span></div>')


def workings_html(method: str, data: str, read_with: str = '') -> str:
    """The "workings" block under a figure: how it is made, what data, what to read it with. Closed by default."""
    rows = [('Method', method), ('Data', data)] + ([('Read with', read_with)] if read_with else [])
    return ('<details class="v4-more v4-work"><summary>Workings</summary>'
            + ''.join(f'<p class="v4-why"><b>{esc(k)}.</b> {esc(v)}</p>' for k, v in rows) + '</details>')


def chart_block_html(title: str, what: str, read: str, source: str, chart_html: str, table_html_: str = '', method_href: str = '') -> str:
    """A chart with its caption pair, a source line, a method link and the table behind it (a chart is never alone: benchmark "do not
    take" list, charts that are empty without script)."""
    top, bottom = block_html(title, what, read, source)
    tab = (f'<details class="v4-more v4-tab"><summary>Table</summary>{table_html_}</details>' if table_html_ else '')
    link = (f'<p class="v4-src"><a href="{esc(method_href, quote=True)}" target="_self">Method →</a></p>' if method_href else '')
    return f'<section class="v4-chart">{top}{chart_html}{bottom}{tab}{link}</section>'


def heat_html(row_labels: list[str], col_labels: list[str], values: list[list[float | None]], fmt: str = '{:+,.0f}', unit: str = '') -> str:
    """A heatmap table: rows by columns, each cell shaded by its size and signed by its sign (the shade is the sign's colour at an
    intensity, never a third scale); a dash for no value."""
    flat = [abs(v) for r in values for v in r if v is not None and v == v]
    top = max(flat) if flat else 1.0
    head_ = ''.join(f'<th>{esc(c)}</th>' for c in col_labels)
    body = ''
    for lbl, r in zip(row_labels, values):
        cells = ''
        for v in r:
            if v is None or v != v:
                cells += '<td class="na">—</td>'
                continue
            k = min(int(abs(v) / top * 4), 4) if top else 0   # 0..4 steps
            cells += f'<td class="h{k} {"up" if v > 0 else "dn" if v < 0 else ""}">{esc(fmt.format(v))}{esc(unit)}</td>'
        body += f'<tr><th>{esc(lbl)}</th>{cells}</tr>'
    return f'<div class="dt-wrap"><table class="dt v4-heat"><thead><tr><th></th>{head_}</tr></thead><tbody>{body}</tbody></table></div>'


def tabs_with_counts(label: str, counts: dict[str, int], key: str, default: str | None = None) -> str | None:
    """Segmented tabs with counts ("Mutual funds · 12"); returns the chosen name. Tabs with no rows are still shown, with 0."""
    names = list(counts)
    if not names:
        return None
    return st.segmented_control(label, names, default=default if default in names else names[0], key=key, required=True,
                                format_func=lambda n: f'{n} · {counts[n]:,}', label_visibility='collapsed')


def sort_note(shown: int, total: int, sorted_by: str) -> str:
    """"12 shown of 340, sorted by value": the line above a list (benchmark principle 4)."""
    return f'<p class="v4-why">{shown:,} shown of {total:,}, sorted by {esc(sorted_by)}.</p>'


# ---- CSV -------------------------------------------------------------------------------------------------------------

def csv_bytes(df: pd.DataFrame) -> bytes:
    """A table as CSV: the column names as shown, plain values, UTF-8, no index. What a reader sees is what they get."""
    buf = io.StringIO()
    df.to_csv(buf, index=False)
    return buf.getvalue().encode('utf-8')


def csv_allowed(sources: tuple[str, ...] = ()) -> bool:
    """A download is offered when the flag is on and none of the table's `sources` is one whose terms forbid it."""
    return CSV_DOWNLOADS and not (set(map(str.lower, sources)) & NO_DOWNLOAD_SOURCES)


def csv_button(df: pd.DataFrame, filename: str, key: str, sources: tuple[str, ...] = ()) -> bool:
    """A small "Download CSV" under a table. Draws nothing (and returns False) while downloads are off, for a source that
    forbids them, or for an empty table."""
    if df is None or df.empty or not csv_allowed(sources):
        return False
    st.download_button('Download CSV', csv_bytes(df), file_name=filename, mime='text/csv', key=key, type='tertiary',
                       icon=':material/download:')
    return True
