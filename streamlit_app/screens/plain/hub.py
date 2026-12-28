"""Evidence: one line a page, each with today's finding."""
from __future__ import annotations

from screens.plain import common as c
from screens.plain import evidence, evidence_more, fund_moves
from ui import plain as p

FIND = {'insiders': evidence.insiders_head, 'funds': evidence.funds_head, 'new-and-exits': fund_moves.head, 'foreign-investors': evidence.foreign_head, 'deals': evidence.deals_head, 'investors': evidence_more.investors_head,
        'sectors': evidence_more.sectors_head, 'warnings': evidence.warnings_head, 'stakes': evidence.stakes_head, 'dates': evidence_more.dates_head, 'offers': evidence_more.offers_head,
        'ideas': evidence_more.ideas_head, 'results': evidence_more.results_head, 'filings-all': evidence_more.filings_head, 'about': lambda ctx: 'What we hold, and what is missing'}


def finding(ctx, path: str) -> str:
    """The page's own headline; a page that cannot be worked out today says nothing here rather than break the list."""
    try:
        return FIND[path](ctx)
    except Exception:  # noqa: BLE001
        return ''


def render():
    ctx = c.ready()
    if ctx is None:
        return
    with p.page():
        p.show(p.h1('The evidence, one finding a page', 'Every set of data we hold is behind one of these.'))
        for g, items in p.GROUPS:
            p.show(p.h2(g) + ''.join(p.lnk('/' + a, t, finding(ctx, a)) for a, t in items))
        p.show(p.h2('Set aside for now') + p.lnk('/track-record', 'Does it work?', 'Past tests. Not used on any page above'))
