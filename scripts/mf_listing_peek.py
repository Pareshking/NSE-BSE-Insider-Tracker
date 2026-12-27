"""MF_LISTING:house:month (27 Dec 2026): what a fund house's own site lists for a month, from GitHub's machines. Read-only, nothing stored.

For a scheme's file that never came: the house's monthly list as our reader sees it, and for Invesco its half-yearly holdings page (31 March and
30 September in full, SEBI's rule), whose list may hold the file the monthly one lacks."""
from __future__ import annotations

import re

WANT = re.compile(r'mid ?cap|business|value|half', re.I)


def run(amc: str, month: str) -> int:
    from collectors.mf_portfolios import find
    from collectors.mf_portfolios.houses import HOUSES
    house = next(h for h in HOUSES if h.key == amc)
    if amc == 'invesco':
        return invesco(month)
    if house.api:
        links = house.api(month)
    elif house.render:
        links = find.links_rendered(house.page, find.shared_browser(), house.click)
    else:
        links = find.links_plain(house.page)
    print(f'{amc}: {len(links)} links; picked for {month}: {len(find.candidates(links, month, house))}')
    token = find.month_tokens(month)
    for t, h in links:
        if WANT.search(f'{t} {h}') or token.search(f'{t} {h}'):
            print('  ', t[:110].replace('\n', ' '), '|', h[:190])
    return 0


def invesco(month: str) -> int:
    from collectors.mf_portfolios import apis2
    s = apis2._session()
    y = month[:4]
    r = s.get(apis2.INVESCO, params={'year': y, 'classification': 'equity'}, timeout=60)
    print('monthly list', r.status_code)
    if r.status_code != 200:
        return 0
    for row in r.json():
        if WANT.search(str(row.get('Name'))):
            print('  ', {k: v for k, v in row.items() if v})
    p = s.get('https://www.invescomutualfund.com/literature-and-form?tab=HalfYearlyHoldings', timeout=60)
    print('half-yearly page', p.status_code, len(p.text), p.url)
    if p.status_code != 200:
        return 0
    text = p.text
    for src in dict.fromkeys(re.findall(r'src="([^"]+\.js[^"]*)"', text)):
        if 'invesco' in src or src.startswith('/'):
            j = s.get(src if src.startswith('http') else 'https://www.invescomutualfund.com' + src, timeout=60)
            if j.status_code in (401, 403, 429):
                print('refused, stopped at', src[:120])
                break
            text += j.text if j.status_code == 200 else ''
    for a in sorted(set(re.findall(r'[\w/.-]*api/[\w/?=&{}$.-]+', text)))[:80]:
        print('  call', a[:160])
    for h in sorted(set(re.findall(r'href="([^"]*half[^"]*)"', p.text, re.I)))[:60]:
        print('  link', h[:200])
    return 0
