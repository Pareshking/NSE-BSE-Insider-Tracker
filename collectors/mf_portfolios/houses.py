"""Fund houses and where each publishes its month-end portfolio (pages from AMFI's Portfolio Disclosure list,
www.amfiindia.com/online-center/portfolio-disclosure, read 19 Nov 2026). Checked one by one against the October and
September 2026 files; a house not here is not collected, and the Funds page says how much of the industry is covered."""
from __future__ import annotations

import calendar
from datetime import date

from collectors.mf_portfolios import apis, apis2
from collectors.mf_portfolios.find import UA, House

_YEAR = date.today().year


def _trust(month: str) -> list[tuple[str, str]]:
    """TRUST MF lists its disclosures from a JSON query (the page draws them from it): every monthly portfolio filed."""
    import requests
    r = requests.post('https://www.trustmf.com/api/api/Trust/GetData', timeout=60, headers={'User-Agent': UA},
                      json={'systemQueryFileName': 'disclosuresweb.xml', 'tagName': 'GetDisclosureByType', 'searchField': '',
                            'searchValue': '', 'sortField': 'uploaddate', 'sortDirection': 'DESC', 'replaceField': '_slug_',
                            'replaceValue': 'portfolio-monthly-disclosure'})
    r.raise_for_status()
    return [(d.get('title') or '', d.get('fileurl') or '') for d in r.json().get('resultSetArray') or []]


def _choice(month: str) -> list[tuple[str, str]]:
    """Choice MF draws its list from a JSON endpoint; the files sit on doc.choicemf.com (the page's own script joins them)."""
    import requests
    r = requests.post('https://choicemf.com/api/monthly-portfolio-report/portfolio-website-list', json={}, timeout=60,
                      headers={'User-Agent': UA})
    r.raise_for_status()
    return [(f"{s.get('scheme_name')} monthly portfolio {d.get('report_date')}",
             'https://doc.choicemf.com/' + str(d.get('file_path')).lstrip('/'))
            for s in (r.json().get('body') or {}).get('data') or [] for d in s.get('reports') or [] if d.get('file_path')]


def _wealthco(month: str) -> list[tuple[str, str]]:
    """The Wealth Company: the page's script data holds each file's name (scheme and date) and its upload address,
    25 a page (`?page=2` and on, back to its launch, not in date order); the visible links are buttons without addresses."""
    import re
    import requests
    kept = apis2.saved_list('wealthco', month)     # the site did not answer GitHub on 28 Dec 2026; months to Aug 2026 were read elsewhere
    if kept:
        return kept
    page = 'https://www.wealthcompanyamc.in/literature-forms/portfolio-documents/monthly/'
    out, n = [], 1
    while True:
        r = requests.get(page, params={'page': n} if n > 1 else None, timeout=60, headers={'User-Agent': UA})
        r.raise_for_status()
        t = r.text.replace('\\"', '"')
        got = [(name, 'https://www.wealthcompanyamc.in' + url) for name, url in
               re.findall(r'"name":"([^"]+)","download_category[^{}]*?"attachment":\{[^{}]*?"url":"(/uploads/[^"]+)"', t)]
        out += got
        pages = re.search(r'"pageCount":(\d+)', t)
        if not got or n >= int(pages[1] if pages else 1):
            return out
        n += 1


def _zerodha(month: str) -> list[tuple[str, str]]:
    """Zerodha (now zerodhacasefunds.com): one workbook per scheme, named and addressed in the page's script data
    (names with spaces, which the plain reader's quoted-address scan does not take)."""
    import re
    import requests
    r = requests.get('https://www.zerodhacasefunds.com/resources/disclosures/portfolio-disclosures', timeout=60,
                     headers={'User-Agent': UA})
    r.raise_for_status()
    t = r.text.replace('\\"', '"')
    return re.findall(r'"name":"([^"]+)","url":"(https://[^"]+/portfolio-disclosures/[^"]+)"', t)


def _edelweiss(month: str) -> list[tuple[str, str]]:
    """Edelweiss: its disclosure page answers 403; its files, on its own site, open to a plain request. Their addresses are in the link
    index (find.INDEX), every month from 2023. 28 Dec 2026."""
    from collectors.mf_portfolios.find import index_links
    return index_links(House('edelweiss', '', apis2.EDELWEISS, index='Edelweiss-Mutual-Fund'))


def _saved(key: str):
    """The month's file addresses from saved_lists.json, for a house whose page refuses GitHub's runners while its files' own server
    may not (28 Dec 2026). The list is taken from the house's page on a machine the page answers: scripts/mf_saved_lists.py."""
    def listed(month: str) -> list[tuple[str, str]]:
        return apis2.saved_list(key, month)
    return listed


def _kotak(month: str) -> list[tuple[str, str]]:
    """Kotak: its pages sit behind a CAPTCHA, which is never solved or gone round. Its month's workbook (every scheme) is on its own open
    file server (vatseelabs-s3.kotakmf.com), a plain download with no check; the addresses are in the link index. 28 Dec 2026, owner's decision."""
    from collectors.mf_portfolios.find import index_links
    return index_links(House('kotak', '', KOTAK, index='Kotak-Mahindra-Mutual-Fund'))


# The page shows one financial year at a time and its file names are random: Oct 2025 to Mar 2026 as its "View by fiscal year" list
# gave them on 28 Dec 2026, each one workbook of every scheme.
JIO = 'https://cdnstorage-ddh3hqhvg3gyedd9.a02.azurefd.net/brcms/jioblackro-'
JIO_2025_26 = {'2025-10': 'mhyj7cgg-d79ce7.xlsx', '2025-11': 'miwp6mf5-6beda3.xlsx', '2025-12': 'mk3xv7lf-c7f711.xlsx',
               '2026-01': 'mlb07mgu-8e880d.xlsx', '2026-02': 'mmit53kd-5e0b16.xlsx', '2026-03': 'mnppoitd-130f41.xlsx'}
KOTAK = 'https://www.kotakmf.com/Information/forms-and-downloads'
HOUSES = [
    House('sbi', 'SBI Mutual Fund', 'https://www.sbimf.com/portfolios', render=True, must=r'all[ -]schemes'),
    House('nippon', 'Nippon India Mutual Fund',
          'https://mf.nipponindiaim.com/investor-service/downloads/factsheet-portfolio-and-other-disclosures',
          must=r'monthly-portfolio'),
    House('absl', 'Aditya Birla Sun Life Mutual Fund', 'https://mutualfund.adityabirlacapital.com/forms-and-downloads/portfolio',
          render=True, must=r'monthly'),
    House('dsp', 'DSP Mutual Fund', 'https://www.dspim.com/mandatory-disclosures/portfolio-disclosures', must=r'month[_ -]?end'),
    House('ppfas', 'PPFAS Mutual Fund', 'https://amc.ppfas.com/downloads/portfolio-disclosure/', must=r'monthly'),
    House('whiteoak', 'WhiteOak Capital Mutual Fund', 'https://mf.whiteoakamc.com/regulatory-disclosures/scheme-portfolios',
          mode='all', api=_saved('whiteoak'), base_exclude=False),
    # the Altiva file is one fund's (a specialised investment fund); May 2026 has only that in the index, so that month is not read
    House('edelweiss', 'Edelweiss Mutual Fund', apis2.EDELWEISS, must=r'edel_portfolio', exclude=r'altiva', api=_edelweiss),
    House('kotak', 'Kotak Mahindra Mutual Fund', KOTAK, must=r'consolidated.?sebi.?portfolio', api=_kotak),
    # its page answers a challenge; the files are on its open server, one workbook of every scheme a month (under one scheme's name),
    # with the second of upload in the name: the owner copies the month's link from the page (28 Dec 2026)
    House('navi', 'Navi Mutual Fund', 'https://navi.com/mutual-fund/downloads/portfolio', api=_saved('navi'), base_exclude=False),
    House('bajaj', 'Bajaj Finserv Mutual Fund', 'https://www.bajajamc.com/downloads', mode='all', api=_saved('bajaj'), base_exclude=False),
    House('barodabnp', 'Baroda BNP Paribas Mutual Fund', 'https://www.barodabnpparibasmf.in/downloads/monthly-portfolio-scheme',
          must=r'monthly', api=apis2.barodabnp),   # the date is in the text beside each link (Nov 2026 file name: no year)
    House('hdfc', 'HDFC Mutual Fund', 'https://www.hdfcfund.com/statutory-disclosure/portfolio/monthly-portfolio',
          api=apis.hdfc, mode='all', must=r'^monthly ', base_exclude=False),
    House('axis', 'Axis Mutual Fund', 'https://www.axismf.com/statutory-disclosures', api=apis.axis,
          must=r'monthly portfolio'),
    House('uti', 'UTI Mutual Fund', 'https://www.utimf.com/downloads/consolidate-all-portfolio-disclosure', api=apis.uti,
          must=r'consolidated portfolio'),
    House('mirae', 'Mirae Asset Mutual Fund', 'https://www.miraeassetmf.co.in/downloads/portfolio', api=apis.mirae,
          mode='all', must=r'^portfolio details as on', base_exclude=False),
    House('motilal', 'Motilal Oswal Mutual Fund', 'https://www.motilaloswalmf.com/downloads/scheme-portfolio-details',
          render=True, must=r'scheme[ -_]portfolio[ -_]details?'),
    House('tata', 'Tata Mutual Fund', 'https://www.tatamutualfund.com/schemes-related/portfolio', render=True,
          must=r'monthly[ -_]portfolio', index='Tata-Mutual-Fund'),   # its page holds recent months only
    House('groww', 'Groww Mutual Fund', 'https://growwmf.in/statutory-disclosure/portfolio', must=r'monthly'),
    House('quantum', 'Quantum Mutual Fund', 'https://www.quantumamc.com/portfolio/combined/-1/1/0/0', must=r'all funds'),
    House('shriram', 'Shriram Mutual Fund', 'https://www.shriramamc.in/investor-statutory-disclosures', must=r'monthly-portfolio',
          index='Shriram-Mutual-Fund'),   # its page holds the current financial year only
    House('nj', 'NJ Mutual Fund', 'https://downloads.njmutualfund.com/njmf_download.php?nme=127', mode='all',
          must=r'monthly[_ -]portfolio'),
    House('capitalmind', 'Capitalmind Mutual Fund', 'https://capitalmindmf.com/statutory-disclosures.html', mode='all',
          must=r'monthly_portfolio_disclosure|cmflexi_portfolio_disclosure'),
    House('oldbridge', 'Old Bridge Mutual Fund', 'https://oldbridgemf.com/statutory-disclosures.html', mode='all',
          must=r'_portfolio_', exclude=r'notice|overlap|(?<![a-z])hy_|half',   # HY_..._March26: the half-yearly one
          index='Old-Bridge-Mutual-Fund',
          # March 2026: only Flexi Cap's monthly file is on the page; the half-yearly statement of the same day has all three schemes in full
          stand_in={'2026-03': 'https://oldbridgemf.com/uploads/HY_OBMF_Portfolio_March26_4d69f7c64f.xlsx'}),   # Jan 2026 and Jun 2026 file names lack '_portfolio_' or the month
    House('abakkus', 'Abakkus Mutual Fund', 'https://www.abakkusmf.com/statutory-disclosures.html',
          must=r'/uploads/(?:\S*monthly_port|abakkus_mf_[a-z]+_\d\d_20\d\d)|^[a-z]+ (?:28|29|30|31), 20\d\d ', api=apis2.abakkus,
          # January's portfolio is on the page only inside the scheme dashboard, sheet "Monthly Portfolio Statement as on January 31, 2026"
          stand_in={'2026-01': 'https://www.abakkusmf.com/uploads/Abakkus_MF_Scheme_Dashboard_Jan_2026_a04452d53b.xlsx'}),   # links in script data, names vary month to month; each with its title (Nov 2026 file name: no year)
    House('jmf', 'JM Financial Mutual Fund', 'https://www.jmfinancialmf.com/downloads/Portfolio-Disclosure', render=True,
          mode='all', must=r'monthly portfolio',
          click=['select:1:Monthly Portfolio of Schemes'] + ['css=li.ant-pagination-next button'] * 60),   # 5 files a page; 60 pages reach back 18 months
    House('boi', 'Bank of India Mutual Fund', 'https://www.boimf.in/investor-corner', render=True, must=r'monthly-portfolio',
          click=['MONTHLY PORTFOLIO']),
    House('iti', 'ITI Mutual Fund', 'https://www.itiamc.com/statuory-disclosure', render=True, must=r'/admin/pdf/\S*monthly_portfolio',
          click=['Portfolio Disclosures'] + [f"css=a[aria-label^='Download Monthly Portfolio'] >> nth={i}" for i in range(16)]),
          # the file's address is only fetched on a click (the links are javascript:void)
    # One month at a time on the page (the current financial year's): open the month list and pick each month in turn.
    House('jioblackrock', 'Jio BlackRock Mutual Fund',
          'https://www.jioblackrockamc.com/statutory-disclosure/disclosures/monthly-portfolio-disclosure', render=True,
          must=r'jioblackrock mutual fund-monthly-portfolio',
          click=[c for m in calendar.month_name[1:] for c in
                 ('css=div.ant-select >> nth=1', f"css=div.ant-select-item-option[title='{m}']")],
          stand_in={m: JIO + f for m, f in JIO_2025_26.items()}),   # the select itself: its inner markup changed (Dec 2026)
    House('trust', 'TRUST Mutual Fund', 'https://www.trustmf.com/disclosures?activeTab=portfolio-disclosures',
          must=r'monthly portfolio', api=_trust),
    # A year and a month at a time: this year's and last year's, each month in turn.
    House('taurus', 'Taurus Mutual Fund', 'https://taurusmutualfund.com/monthly-portfolio', render=True, mode='all',
          must=r'monthly_portfolio',
          click=[c for y in (_YEAR, _YEAR - 1) for c in [f'select:0:{y}'] + [f'select:1:{m}' for m in calendar.month_name[1:]]]),
    House('choice', 'Choice Mutual Fund', 'https://choicemf.com/disclosures/monthly-portfolio', mode='all', api=_choice),
    House('wealthco', 'The Wealth Company Mutual Fund', 'https://www.wealthcompanyamc.in/literature-forms/portfolio-documents/monthly/',
          mode='all', must=r'^monthly\b', api=_wealthco),
    House('samco', 'Samco Mutual Fund', 'https://www.samcomf.com/StatutoryDisclosure', mode='all',
          must=r'media\.samcomf\.com/\S*in_mf_monthly_portfolio'),   # each file is also linked via a redirect; keep one
    House('unifi', 'Unifi Mutual Fund', 'https://unifimf.com/statutorydocuments/', mode='all',
          must=r'/mp-unifi-|-monthly(?:-\d)?\.xlsx?'),
    House('zerodha', 'Zerodha Mutual Fund', 'https://www.zerodhacasefunds.com/resources/disclosures/portfolio-disclosures',
          mode='all', must=r'monthly portfolio', api=_zerodha),
    # Houses whose page draws its list from a service (collectors/mf_portfolios/apis2.py); `page` is where a person looks.
    House('franklin', 'Franklin Templeton Mutual Fund', 'https://www.franklintempletonindia.com/reports',
          must=r'monthly-portfolio', api=apis2.franklin),
    House('hsbc', 'HSBC Mutual Fund', apis2.HSBC, mode='all', exclude=r'additional-information', api=apis2.hsbc),
    House('canara', 'Canara Robeco Mutual Fund', apis2.CANARA, mode='all', api=apis2.canara),
    House('invesco', 'Invesco Mutual Fund', 'https://www.invescomutualfund.com/literature-forms/monthly-holdings/equity',
          mode='all', api=apis2.invesco),
    House('quant', 'quant Mutual Fund', 'https://quantmutual.com/statutory-disclosures', must=r'monthly_portfolio',
          api=apis2.quant),
    House('sundaram', 'Sundaram Mutual Fund', apis2.SUNDARAM, mode='all', must=r'monthly portfolio disclosure',
          exclude=r'fixed income', api=apis2.sundaram),
    House('lic', 'LIC Mutual Fund', 'https://www.licmf.com/downloads/monthly-portfolio', mode='all', must=r'monthly',
          api=apis2.lic),
    House('pgim', 'PGIM India Mutual Fund', 'https://www.pgimindia.com/mutual-funds/disclosures/Portfolios/Monthly-Portfolio',
          mode='all', api=apis2.pgim),
    House('bandhan', 'Bandhan Mutual Fund', apis2.BANDHAN, mode='all', api=apis2.bandhan),
    House('one360', '360 ONE Mutual Fund', apis2.ONE360, must=r'monthly_portfolio', exclude=r'overlap', api=apis2.one360),
    # The downloads list shows only after the visitor declares "I am NOT a US person / resident of Canada"; the owner
    # authorised that declaration for this collector (19 Nov 2026). One workbook for all schemes.
    House('mahindra', 'Mahindra Manulife Mutual Fund', apis2.MAHINDRA, must=r'monthly portfolio disclosure',
          api=apis2.mahindra),
    # One zip a month (a workbook per scheme); the list service answers a GitHub runner, not a machine outside India.
    House('icici', 'ICICI Prudential Mutual Fund', apis2.ICICI, must=r'monthly portfolio', api=apis2.icici),
    # A workbook per scheme (Flexi Cap, Multi Asset Allocation, a liquid fund of funds), from its content service.
    House('alphagrep', 'AlphaGrep Mutual Fund', apis2.ALPHAGREP, mode='all', must=r'monthly portfolio',
          api=apis2.alphagrep),
    House('helios', 'Helios Mutual Fund', 'https://www.heliosmf.in/portfolio-disclosure', mode='all',
          must=r'month?t?ly[ -_]portfolio|fund-28th-february-2026'),   # a workbook per scheme; some names are misspelt 'Monthtly'
]


def _lic_pages(month: str) -> list[str]:
    """LIC Pension Fund lists one month at a time (year and month in the address), ten files a page."""
    y, m = (int(x) for x in month.split('-'))
    base = 'https://www.licpensionfund.in/index.php/public-disclosures/portfolio-disclosures'
    return [f'{base}?year={y}&month={m}&page={p}' for p in (1, 2, 3)]


# NPS pension fund managers (PFRDA): each files every scheme's portfolio as on the month end (Scheme E, C, G in Tier I
# and II, central and state government, corporate CG, NPS Lite, APY ...), in the PFRDA form: Particulars, ISIN No.,
# Industry, Quantity, Market Value (in rupees), % of Portfolio. Pages from NPS Trust's list
# (npstrust.org.in/scheme-portfolio, read 19 Nov 2026), checked one by one against the October and September 2026 files.
PENSION = [
    House('nps_sbi', 'SBI Pension Funds', 'https://www.sbipensionfunds.co.in/disclosures/portfolio-details/',
          api=apis.nps_sbi, must=r'portfolio details', kind='pension', value_unit='rupee',
          # listed under another name than the other months
          stand_in={'2026-02': 'https://www.sbipensionfunds.co.in/uploads/Website_Report_Feb26_55241952eb.xlsx'}),
    # The site sends an incomplete certificate chain that Python's TLS does not complete; the browser does.
    House('nps_lic', 'LIC Pension Fund', 'https://www.licpensionfund.in/index.php/public-disclosures/portfolio-disclosures',
          render=True, mode='all', must=r'/PageContentPdf/', pages=_lic_pages, browser_fetch=True, kind='pension',
          value_unit='rupee'),
    House('nps_icici', 'ICICI Pension Fund', 'https://www.icicipension.in/public_disclosure/portfolio_details',
          api=apis.nps_icici, must=r'monthly report', kind='pension', value_unit='rupee'),
    House('nps_absl', 'Aditya Birla Sun Life Pension Fund', 'https://pensionfund.adityabirlacapital.com/public-disclosure',
          must=r'portfolio_abslpm', kind='pension', value_unit='rupee'),
    House('nps_axis', 'Axis Pension Fund', 'https://www.axispensionfund.com/public-disclosures/portfolio-details',
          api=apis.nps_axis, kind='pension', value_unit='rupee'),
    # refuses a script that says it is a browser, serves one under its own name (28 Dec 2026); lists every month
    House('nps_hdfc', 'HDFC Pension Fund', 'https://www.hdfcpension.com/public-disclosures/',
          must=r'monthly-website-forms', own_name=True, kind='pension', value_unit='rupee'),
    House('nps_dsp', 'DSP Pension Fund', 'https://www.dsppension.com/public-disclosures', render=True,
          must=r'monthly_website_portfolio', kind='pension', value_unit='rupee'),
]
# Not collected (19 Nov 2026, read again 28 Dec 2026), none worked around:
#   UTI Pension Fund (utipension.com): a browser check in front of the site (28 Dec 2026).
#   Kotak Mahindra Pension Fund (kotakpensionfund.com/Kotak/Portfolio): 403, and the file list call is sent to a bot
#     check (Radware, validate.perfdrive.com).
#   Tata Pension (tatapensionfund.com/public-disclosure-and-nav): the Portfolio tab's list never loads in a browser we
#     run ('Loading documents...'; the list calls are encrypted) and its Download buttons carry no addresses.
#   Max Life Pension Fund is not on NPS Trust's list of ten pension funds any more (npstrust.org.in/pfs-under-nps, read 28 Dec 2026).

# Mutual fund houses on AMFI's list (www.amfiindia.com/online-center/portfolio-disclosure, read 19 Nov 2026) that are
# not collected, with the reason, for the Funds page's "is this complete?" line. Each was tried on 19 Nov 2026 from a
# cloud machine; none is worked around (no CAPTCHA or bot check is solved). .github/workflows/mf-probe.yml asks the
# blocked ones again from a GitHub runner.
NOT_COLLECTED = [
    ('Union Mutual Fund', 'its site refuses connections from outside India (a GitHub runner too); a collector waits '
                          'for a runner in India (needs_india_runner, not yet verified)'),
    ('ASK Mutual Fund', 'a liquid fund only so far: no equity'),
    ('Monarch Mutual Fund', 'an overnight fund only: no equity'),
    ('Carnelian Mutual Fund', 'a liquid fund only so far: no equity'),
    ('IL&FS Mutual Fund (IDF)', 'an infrastructure debt fund: no equity'),
    ('Angel One Mutual Fund', 'its site answers HTTP 403 (AWS load balancer, "403 Forbidden") to the GitHub runners the '
                              'collector runs on, to a plain request and to a browser visit'),
]

# Houses whose page or list service refuses the GitHub runners the collector runs on. Angel One, WhiteOak and Bajaj
# answered HTTP 403 in every Mutual fund portfolios run since 19 Nov 2026 (44514251606, 44654006211); all four answer
# 403 to an ordinary browser visit from a runner too (probes 44663322178 and 44666019308, 20 Nov 2026: Angel One from an
# AWS load balancer, WhiteOak and Bajaj from CloudFront, Edelweiss "Access Denied"). The same requests are answered from
# a cloud machine elsewhere (20 Nov 2026), so nothing in the request is wrong: the runners' addresses are refused.
# WhiteOak and Bajaj are read since 28 Dec 2026: their lists are taken where the page answers (saved_lists.json), the files
# from the house's own file server. Edelweiss too since then: its page refuses, its files open, and the link index has every
# month's address (`_edelweiss`). The one below is listed in NOT_COLLECTED and left out of the default run. Access
# requests: docs/MF_ACCESS_REQUESTS.md.
RUNNER_BLOCKED = [
    House('angelone', 'Angel One Mutual Fund', 'https://www.angelonemf.com/downloads', mode='all', must=r'monthly-portfolio'),
]

# Union refuses connections from outside India (geography, not a bot check): every machine we have (a cloud machine,
# GitHub runners) is refused at the connection, so its page has never been seen and this reading of it is NOT
# verified: the disclosure page as AMFI's list and the probe name it, read in a browser, the month's file picked by the
# month and file rules alone (no house-specific pattern, since none could be checked). To be checked, and given a
# `must` pattern, on the first run from a runner in India: python scripts/mf_portfolios.py --house union --dry-run.
INDIA_ONLY = [
    House('union', 'Union Mutual Fund', 'https://www.unionmf.com/downloads/disclosures/portfolio-disclosure', render=True,
          needs_india_runner=True),
]

HOUSES = HOUSES + PENSION
BY_KEY = {h.key: h for h in HOUSES + RUNNER_BLOCKED + INDIA_ONLY}
