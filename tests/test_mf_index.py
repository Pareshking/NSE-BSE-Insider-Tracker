"""The second place to look for a house's month (find.INDEX, Advisorkhoj's link index): only links to the house's own
site, only files, labelled as a monthly portfolio; used only when the house's own page gives no file. Fakes only."""
from __future__ import annotations

import mf_portfolios as mp
from collectors.mf_portfolios import find
from collectors.mf_portfolios.find import House

TATA = House('tata', 'Tata Mutual Fund', 'https://www.tatamutualfund.com/schemes-related/portfolio',
             must=r'monthly[ -_]portfolio', index='Tata-Mutual-Fund')
OLDB = House('oldbridge', 'Old Bridge Mutual Fund', 'https://oldbridgemf.com/statutory-disclosures.html', mode='all',
             must=r'_portfolio_', exclude=r'notice|overlap|(?<![a-z])hy_|half', index='Old-Bridge-Mutual-Fund')


def test_site_of_keeps_the_registered_domain():
    assert find.site_of('https://betacms.tatamutualfund.com/system/files/a.xlsx') == 'tatamutualfund.com'
    assert find.site_of('https://cdn.shriramamc.in/x.xls?_gl=1') == 'shriramamc.in'
    assert find.site_of('https://www.miraeassetmf.co.in/downloads') == 'miraeassetmf.co.in'


def test_index_takes_only_the_house_own_site(monkeypatch):
    links = [('Monthly Portfolio Disclosure - October 2025', 'https://betacms.tatamutualfund.com/f/Oct.xlsx'),
             ('Monthly Portfolio Disclosure - October 2025', 'https://www.advisorkhoj.com/copy/Oct.xlsx'),
             ('Monthly Portfolio Disclosure - October 2025', 'https://elsewhere.example/Oct.xlsx')]
    seen = []
    monkeypatch.setattr(find, 'links_plain', lambda url, session=None: seen.append(url) or links)
    assert find.index_links(TATA) == links[:1]
    assert seen == ['https://www.advisorkhoj.com/form-download-centre/Mutual-Funds/Tata-Mutual-Fund/Monthly-Portfolio-Disclosures']


def test_index_label_dates_an_opaque_file_name():
    # Old Bridge June 2026: 'OBFE_9d7d1d029f.xlsx' names neither the month nor '_portfolio_'; the index's label does
    links = [('Monthly Portfolio Disclosure - Focused Fund - June 2026', 'https://www.oldbridgemf.com/uploads/OBFE_9d.xlsx'),
             ('Monthly Portfolio Disclosure - Arbitrage Fund - June 2026', 'https://www.oldbridgemf.com/uploads/OBAF_19.xlsx'),
             ('June 2026', 'https://www.oldbridgemf.com/uploads/OLD_BRIDGE_MF_Factsheet_9e.pdf'),
             ('Monthly Portfolio Disclosure - Focused Fund - May 2026', 'https://www.oldbridgemf.com/uploads/OBFE_5a.xlsx')]
    assert find.candidates(links, '2026-06', OLDB) == []          # the house's own rules: not dated as its page names them
    assert find.index_candidates(links, '2026-06', OLDB) == [links[0][1], links[1][1]]


def test_index_never_takes_a_page_link_as_a_file():
    # Bandhan / Baroda BNP in the index: a link to the house's disclosures page, not a file (the api house's
    # relaxation, 'an api lists files', must not carry over)
    h = House('bandhan', 'Bandhan Mutual Fund', 'https://bandhanmutual.com/downloads/disclosures', api=lambda m: [],
              index='Bandhan-Mutual-Fund')
    links = [('Monthly Portfolio Disclosure - December 2025', 'https://bandhanmutual.com/downloads/disclosures')]
    assert find.index_candidates(links, '2025-12', h) == []


def _no_download(monkeypatch):
    monkeypatch.setattr(mp, '_download', lambda u, timeout=180: (b'', None, 404))
    monkeypatch.setattr('raw_capture.capture', lambda *a, **k: None)


def test_collect_reads_the_index_only_when_the_page_gives_no_file(monkeypatch):
    _no_download(monkeypatch)
    page = [('Monthly Portfolio as on 30th November 2026', 'https://www.tatamutualfund.com/f/Monthly Portfolio Nov 2026.xlsx')]
    idx = [('Monthly Portfolio Disclosure - October 2025', 'https://betacms.tatamutualfund.com/f/Monthly Portfolio Oct 2025.xlsx')]
    calls = []
    monkeypatch.setattr(find, 'links_plain', lambda url, session=None: calls.append(url) or (idx if 'advisorkhoj' in url else page))
    out = {r['month']: r for r in mp.collect_house(TATA, ['2026-11', '2025-10', '2025-09'])}
    assert out['2026-11']['files'] == [page[0][1]] and 'source' not in out['2026-11']
    assert out['2025-10']['files'] == [idx[0][1]] and out['2025-10']['source'] == 'index'
    assert out['2025-09']['why'] == 'no file for the month on the page, nor in the index'
    assert sum('advisorkhoj' in c for c in calls) == 1           # the index read once per run


def test_collect_falls_back_when_the_page_is_not_read(monkeypatch):
    _no_download(monkeypatch)
    idx = [('Monthly Portfolio Disclosure - October 2025', 'https://betacms.tatamutualfund.com/f/Monthly Portfolio Oct 2025.xlsx')]

    def links(url, session=None):
        if 'advisorkhoj' in url:
            return idx
        raise ConnectionError('down')
    monkeypatch.setattr(find, 'links_plain', links)
    out = {r['month']: r for r in mp.collect_house(TATA, ['2025-10', '2025-11'])}
    assert out['2025-10']['source'] == 'index' and out['2025-10']['files'] == [idx[0][1]]
    assert out['2025-11']['why'].startswith('page not read (ConnectionError: down)') and out['2025-11']['why'].endswith('nor in the index')


def test_a_house_without_index_is_unchanged(monkeypatch):
    def links(url, session=None):
        assert 'advisorkhoj' not in url
        raise ConnectionError('down')
    monkeypatch.setattr(find, 'links_plain', links)
    h = House('x', 'X Mutual Fund', 'https://x.example/')
    out = mp.collect_house(h, ['2025-10'])
    assert out == [{'house': 'x', 'month': '2025-10', 'found': False, 'why': 'page not read (ConnectionError: down)'}]


def test_one_file_at_two_addresses_is_counted_once(monkeypatch):
    """Bandhan posted September 2026's Innovation Fund twice, the same bytes at two addresses (28 Dec 2026)."""
    import pandas as pd
    urls = ['https://x.example/a/fund.xlsx', 'https://x.example/b/fund.xlsx', 'https://x.example/other.xlsx']
    bodies = dict(zip(urls, (b'one', b'one', b'two')))
    monkeypatch.setattr(mp, '_download', lambda u, timeout=180: (bodies[u], None, 200))
    monkeypatch.setattr('raw_capture.capture', lambda *a, **k: None)
    monkeypatch.setattr(find, 'candidates', lambda links, month, house: urls)

    def parsed(body, u, unit):
        df = pd.DataFrame([{'sheet': 's', 'scheme': body.decode(), 'isin': 'INE001A01010', 'name': 'A', 'quantity': 10.0, 'value_lakh': 1.0}])
        return df, {}, None, pd.DataFrame()
    monkeypatch.setattr(mp, 'file_lines', parsed)
    monkeypatch.setattr(mp.mf_holdings, 'hedges', lambda *a, **k: (pd.DataFrame(columns=mp.mf_holdings.HEDGE_COLS), {}))
    h = House('x', 'X Mutual Fund', 'https://x.example/', api=lambda m: [('t', u) for u in urls])
    r = mp.collect_house(h, ['2026-09'])[0]
    assert list(r['rows']['scheme']) == ['one', 'two'] and r['same_file_twice'] == 1

    recs = [{'url': u, 'http_status': 200, 'sha256': bodies[u].decode(), 'blob_key': u, 'covers': {'month': '2026-09'}} for u in urls]
    monkeypatch.setattr(mp, 'raw_records', lambda r2, house: recs)
    monkeypatch.setattr('clean_writer.get_blob', lambda r2, k: bodies[k])
    monkeypatch.setattr(mp.mf_holdings, 'parse_workbook', lambda b, name, unit: parsed(b, name, unit)[:2])
    assert list(mp.raw_rows(None, h, {'2026-09'})['2026-09']['scheme']) == ['one', 'two']
