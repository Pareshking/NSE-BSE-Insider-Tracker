"""The redesign's shared components (streamlit_app/ui/v4.py, v4.css): markup, escaping, and the CSV rule."""
from __future__ import annotations

import sys

import pandas as pd
from conftest import ROOT

sys.path.insert(0, str(ROOT / 'streamlit_app'))
from ui import theme, v4  # noqa: E402


def test_head_has_the_section_dot_a_large_headline_and_only_what_it_is_given():
    h = v4.head_html('Foreign investors', 'FPIs <b>sold</b> ₹35 Cr', 'One line.', 'Data to <b>28 Nov</b>', sec='foreign')
    assert 'data-sec="foreign"' in h and '<i></i>Foreign investors' in h and '<h1>FPIs <b>sold</b> ₹35 Cr</h1>' in h
    assert 'class="v4-dek">One line.' in h and 'class="v4-meta">Data to <b>28 Nov</b>' in h
    bare = v4.head_html('Funds', 'Headline')
    assert 'v4-dek' not in bare and 'v4-meta' not in bare and 'data-sec' not in bare
    assert 'data-sec' not in v4.head_html('X', 'Y', sec='not-a-section')            # an unknown section hue is not written


def test_tiles_colour_the_numeral_for_its_sign_only_and_escape_text():
    h = v4.tiles_html([('FPI <net>', '−₹35 Cr', 'to 18 Nov', 'down'), ('Filed', '3 of 3', 'companies'), ('Odd', '1', 'x', 'loud')])
    assert 'FPI &lt;net&gt;' in h and '<div class="n down">−₹35 Cr</div>' in h
    assert '<div class="n ">3 of 3</div>' in h and '<div class="n ">1</div>' in h    # no tone, or one that is not a sign: plain


def test_question_escapes_the_question_and_why_but_not_the_answer_html():
    h = v4.question_html('Is <b>x</b>?', 'Yes, <b>5%</b>', 'Because <script>', anchor='a"b')
    assert 'Is &lt;b&gt;x&lt;/b&gt;?' in h and 'Yes, <b>5%</b>' in h and 'Because &lt;script&gt;' in h and 'id="a&quot;b"' in h
    assert 'v4-why' not in v4.question_html('Q', 'A')


def test_table_uses_the_shared_markup_and_shows_the_empty_text_when_there_are_no_rows():
    cols = [('a', 'Name', 'l'), ('b', 'Value', 'r')]
    h = v4.table_html(cols, [{'a': 'X', 'b': '<b>1</b>'}, {'a': 'Y'}])
    assert '<th class="l">Name</th>' in h and '<td class="r"><b>1</b></td>' in h and '<td class="r"></td>' in h
    assert v4.table_html(cols, [], empty='Nothing.') == '<p class="dt-empty">Nothing.</p>'


def test_jump_and_deeper_link_by_address_inside_the_app():
    assert '<a href="#flows">Money in</a>' in v4.jump_html([('flows', 'Money in')])
    h = v4.deeper_html([('funds', 'Funds', 'What funds bought')], sec='funds')
    assert 'href="/funds" target="_self"' in h and 'data-sec="funds"' in h and 'Go deeper' in h


def test_csv_is_what_the_reader_sees_and_follows_the_owners_decision():
    # owner, 28 Nov 2026: every source's data may be used and downloaded; the owner takes responsibility
    df = pd.DataFrame({'Company': ['A, Ltd', 'B'], 'Change, points': [1.5, -0.8]})
    assert v4.csv_bytes(df).decode() == 'Company,"Change, points"\n"A, Ltd",1.5\nB,-0.8\n'
    assert v4.CSV_DOWNLOADS is True and v4.csv_allowed() and v4.csv_allowed(('nse', 'bse', 'nsdl', 'amfi', 'sebi'))
    assert not v4.csv_button(pd.DataFrame(), 'x.csv', 'k')                               # an empty table has no download


def test_csv_can_be_switched_off_or_a_source_refused_by_the_hook(monkeypatch):
    assert v4.NO_DOWNLOAD_SOURCES == frozenset()                                        # no source is refused
    monkeypatch.setattr(v4, 'NO_DOWNLOAD_SOURCES', frozenset({'somesource'}))
    assert not v4.csv_allowed(('NSE', 'SomeSource')) and v4.csv_allowed(('nse',))       # the hook still works if the owner ever wants it
    monkeypatch.setattr(v4, 'CSV_DOWNLOADS', False)
    assert not v4.csv_allowed() and not v4.csv_allowed(('nse',))
    assert not v4.csv_button(pd.DataFrame({'a': [1]}), 'x.csv', 'k')                     # off: nothing is drawn


def test_the_stylesheet_reads_tokens_only_and_is_loaded_last():
    css = (theme.HERE / 'v4.css').read_text(encoding='utf-8')
    import re
    assert not re.search(r'#[0-9a-fA-F]{3,8}\b', re.sub(r'/\*.*?\*/', '', css, flags=re.S))     # no colour of its own
    assert 'important' not in re.sub(r'/\*.*?\*/', '', css, flags=re.S) and theme.CSS_FILES[-2:] == ('v4.css', 'plain.css')   # the plain kit's rules start with .pl or .st-key-pl_
    for token in ('fs-v4-headline', 'fs-v4-dek', 'fs-v4-numeral', 'series-mf', 'own-promoter', 'mark-sast', 'series-dii'):
        assert token in {**theme.COLORS, **theme.TYPE}, token


def test_the_site_preview_waits_for_the_kits_head_too():
    # 28 Nov 2026: the preview waited for '.head h1' only, so every page rebuilt on the kit timed out after 90 s and failed the run.
    # Read as text: the script imports Playwright, which the test job does not have.
    import re
    src = (ROOT / 'scripts' / 'site_screenshots.py').read_text(encoding='utf-8')
    sel = re.search(r"^HEAD_SELECTOR = '([^']+)'", src, flags=re.M).group(1)
    assert '.head h1' in sel and '.v4-head h1' in sel and 'wait_for_selector(HEAD_SELECTOR' in src
    assert re.search(r'class="v4-head[ "][^>]*>.*<h1>', v4.head_html('Funds', 'Headline'), flags=re.S)   # an h1 inside .v4-head


def test_the_glossary_has_every_field_unique_ids_and_numbers_from_the_code():
    # 28 Nov 2026: the glossary's numbers are the constants the pages apply, so it cannot drift from them
    from screens import glossary
    from insiders_clean import evidence, ideas, signals
    terms = glossary._terms()
    ids = [t['id'] for t in terms]
    assert len(ids) == len(set(ids)) >= 20
    assert all(t['term'] and t['plain'] and t['here'] and t['group'] for t in terms)
    by = {t['id']: t for t in terms}
    assert f'₹{signals.TOKEN_MAX_VALUE / 1e5:.0f} lakh' in by['token']['plain'] and f'{signals.TOKEN_MIN_MCAP / 1e7:,.0f} crore' in by['token']['plain']
    assert str(evidence.MIN_CASES) in by['ev-few']['plain'] and f'₹{ideas.MIN_VALUE / 1e5:.0f} lakh' in by['clubbed']['here']
    assert '5%, 10%, 15%, 20%, 25%, 50% and 75%' in by['sast']['here']
    html = glossary.page_html(terms)
    assert html.count('class="v4-term"') == len(terms) and 'On this page' in html and 'v4-head' in html
    assert all(f'href="#{g}"' in html for g in ('who', 'trades-and-filings', 'holdings', 'money-time-and-size', 'evidence-labels'))


def test_the_glossary_page_renders_in_the_app():
    from streamlit.testing.v1 import AppTest
    from test_ui_pages import APP_PATHS
    at = AppTest.from_string(APP_PATHS + """
from ui import theme
theme.inject()
from screens import glossary
glossary.render()
""", default_timeout=60)
    at.run()
    assert not at.exception, at.exception[0].value
    h = ' '.join(str(getattr(e, 'body', '')) for e in at.get('html'))
    assert 'The words this site uses' in h and 'Lakh and crore' in h and 'Token buy' in h and 'id="sast"' in h


def test_the_method_page_reads_its_numbers_from_the_code_and_has_every_section():
    # 28 Nov 2026: the method page's figures are the constants the pages apply, so it cannot drift from them
    from screens import method
    from insiders_clean import evidence, ideas, signals
    from ui.dates import PRODUCT_START
    secs = method.sections()
    anchors = [a for a, *_ in secs]
    assert len(anchors) == len(set(anchors)) and {'sources', 'window', 'decision', 'evidence', 'missing', 'advice'} <= set(anchors)
    assert all(q and ans and why for _, q, ans, why in secs)
    text = ' '.join(f'{ans} {why}' for _, _, ans, why in secs)
    assert f'{PRODUCT_START.day} {PRODUCT_START:%B %Y}' in text
    assert f'₹{signals.TOKEN_MAX_VALUE / 1e5:.0f} lakh' in text and f'{signals.TOKEN_MIN_MCAP / 1e7:,.0f} crore' in text
    assert f'₹{ideas.MIN_VALUE / 1e5:.0f} lakh' in text and f'Fewer than {evidence.MIN_CASES} cases' in text
    html = method.page_html()
    assert html.count('class="v4-q"') == len(secs) and 'On this page' in html and 'v4-head' in html and html.count('<table') == 1
    assert all(f'href="#{a}"' in html for a in anchors)
    assert all(row[0] and row[1] and row[2] for row in method.SOURCES)


def test_the_method_page_renders_in_the_app():
    from streamlit.testing.v1 import AppTest
    from test_ui_pages import APP_PATHS
    at = AppTest.from_string(APP_PATHS + """
from ui import theme
theme.inject()
from screens import method
method.render()
""", default_timeout=60)
    at.run()
    assert not at.exception, at.exception[0].value


def test_a_verdict_head_carries_a_tone_bar_only_for_a_sign():
    from ui import v4
    assert 'data-tone="up"' in v4.head_html('', 'x', tone='up') and 'data-tone="warn"' in v4.head_html('', 'x', tone='warn')
    assert 'data-tone' not in v4.head_html('', 'x', tone='purple') and 'data-tone' not in v4.head_html('', 'x')
    assert '<div class="lead">' in v4.head_html('', 'x', lead_html='<div class="lead">n</div>')


def test_the_top_bar_overflow_button_is_a_hamburger_that_stays_readable_to_screen_readers():
    # 28 Nov 2026 (owner): "9 more" is drawn as a hamburger; the "More" menu (it has an arrow) is not touched
    from pathlib import Path
    css = (Path(__file__).resolve().parent.parent / 'streamlit_app' / 'ui' / 'v4.css').read_text(encoding='utf-8')
    assert '[data-testid="stTopNavSection"]:not(:has(svg))::after' in css
    rule = css.split('[data-testid="stTopNavSection"]:not(:has(svg)) > span', 1)[1].split('}', 1)[0]
    assert 'clip-path' in rule and 'display: none' not in rule   # hidden visually, not removed from the accessibility tree


def test_a_long_note_shows_its_first_sentences_and_keeps_the_rest_under_more():
    # 28 Nov 2026 (owner: "do you need such long sentences?"): short first, the detail one click away, nothing dropped
    from ui import v4
    long = ('First sentence stays. Second one is short too. ' + 'A very long third sentence ' * 8 + 'ends here. Fourth.')
    shown, rest = v4.split_more(long, limit=12)
    assert shown == 'First sentence stays. Second one is short too.' and rest.endswith('Fourth.')
    assert ' '.join([shown, rest]).split() == long.split()                          # every word is still on the page
    html = v4.note_html(long, limit=12)
    assert html.count('<p class="v4-why">') == 2 and '<details class="v4-more"><summary>More</summary>' in html
    assert '<details' not in v4.note_html('Short. Also short.')                      # a short note has no disclosure
    one, none = v4.split_more('One long sentence with no full stop inside it at all but many words ' * 3, limit=5)
    assert none == '' and one.startswith('One long')                                  # never fewer than the first sentence
    assert 'dt-foot' in v4.foot_html('<p class="dt-foot">' + long + '</p>') and '<details' in v4.foot_html('<p class="dt-foot">' + long + '</p>')
    link = '<p class="dt-foot"><a href="/x">All →</a></p>'
    assert v4.foot_html(link) == link


def test_data_quality_reasons_are_short_labels():
    # the labels of the "Removed" and "Held back" lists: a few words each (owner, 28 Nov 2026)
    from screens import data_status
    long = {k: v for k, v in data_status.REASONS.items() if len(v.split()) > 6}
    assert not long, long


def test_the_site_inventory_is_current_and_complete():
    # 28 Nov 2026 (owner: "make an inventory of all the pages, section by section ... everything must be documented")
    import subprocess
    import sys
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    r = subprocess.run([sys.executable, str(root / 'scripts' / 'site_inventory.py'), '--check'], capture_output=True, text=True)
    assert r.returncode == 0, 'docs/SITE_INVENTORY.md is out of date: run python scripts/site_inventory.py'
    doc = (root / 'docs' / 'SITE_INVENTORY.md').read_text(encoding='utf-8')
    app = (root / 'streamlit_app' / 'app.py').read_text(encoding='utf-8')
    import re
    for url in re.findall(r"url_path='([a-z-]*)'", app):   # every registered page has its heading in the inventory
        assert (f'`/{url}`' in doc) or url == '' or url.startswith('moved'), url
    for part in ('## 1. Pages and sections', '## 2. Data held', '### 3a.', '### 3b.', '### 3c.', '### 3d.'):
        assert part in doc, part


def test_a_stat_is_never_a_bare_number_and_range_status_is_honest_about_short_history():
    from ui import v4
    import pytest
    hist = [float(i) for i in range(1, 21)]
    assert v4.range_status(hist, 25) == ('highest in the 20 days held', 'up')
    assert v4.range_status(hist, 0) == ('lowest in the 20 days held', 'down')
    assert v4.range_status(hist, 10) == ('inside its usual range', '')
    assert v4.range_status(hist, 20.0) == ('highest in the 20 days held', 'up')      # level with the history's highest counts as a high
    assert v4.range_status(hist, 19.99)[0] == 'above its usual range'                # past the 90th percentile (18), short of the maximum
    assert v4.range_status(hist, 1.5)[0] == 'below its usual range'
    assert 'too little history' in v4.range_status([1, 2, 3], 2)[0] and v4.range_status([1, 2, 3], 2)[1] == ''
    assert v4.range_status(hist, None)[0] == 'no value'
    html = v4.stat_html('Foreign investors, net', '₹4,200 Cr', 'up', prior=('Same period a year ago', '₹1,100 Cr'), status=('inside its usual range', ''))
    assert 'Same period a year ago' in html and 'inside its usual range' in html and 'v4-kpi' in html
    assert 'only 6 days held' in v4.stat_html('x', '1', why_no_context='only 6 days held')
    with pytest.raises(ValueError):
        v4.stat_html('x', '1')


def test_the_benchmark_sections_build():
    from ui import v4
    k = v4.key_date_html('Next results', '29 Oct 2026', 3, 'TCS')
    assert 'in 3 days' in k and 'TCS' in k and 'today' in v4.key_date_html('x', 'd', 0) and '2 days ago' in v4.key_date_html('x', 'd', -2)
    e = v4.empty_html('No deals', 'NSDL purchases are not loaded for this period', 'They arrive a day late.')
    assert 'class="v4-empty"' in e and 'not loaded' in e
    b = v4.band_html(55, 0, 100, usual=(30, 70), label='P/E')
    assert 'left:55.0%' in b and 'width:40.0%' in b and 'aria-label' in b
    assert 'Method' in v4.workings_html('Net of buys and sells.', 'NSDL daily.') and '<details' in v4.workings_html('m', 'd', 'r')
    c = v4.chart_block_html('Flows', 'What it is.', 'Read the bars.', 'NSDL', '<svg></svg>', '<table></table>', '/method')
    assert 'v4-chart' in c and 'Table' in c and 'Method →' in c and 'Source: NSDL' in c
    assert 'Table' not in v4.chart_block_html('t', 'w', 'r', 's', '<svg></svg>')
    h = v4.heat_html(['IT', 'Banks'], ['1M', '3M'], [[100.0, -50.0], [None, 25.0]])
    assert 'class="h4 up"' in h and 'class="h2 dn"' in h and 'class="na">—' in h
    assert 'shown of' in v4.sort_note(12, 340, 'value')


def test_the_trade_table_has_shares_price_value_size_and_since_as_columns():
    import pandas as pd
    from ui import trade_table as tt
    df = pd.DataFrame({'broadcast_date': ['2026-09-30'], 'company': ['Acme'], 'nse_symbol': ['ACME'], 'person_name': ['A Founder'],
                       'person_role': ['promoter'], 'side': ['BUY'], 'quantity': [1000], 'price': [100.0], 'value': [1e5],
                       'pct_of_mcap': [0.01], 'isin': ['INE1']})
    prices = pd.DataFrame({'isin': ['INE1'], 'latest_close': [120.0]})
    out = tt.trade_frame(df, prices)
    assert out.loc[0, 'qty'] == 1000 and out.loc[0, 'price'] == 100 and out.loc[0, 'now'] == 120 and round(out.loc[0, 'since'], 6) == 20.0
    assert [c.key for c in tt.cols()] == ['date', 'company', 'who', 'qty', 'price', 'value', 'pct', 'now', 'since']
    assert [c.key for c in tt.cols(company=False)][1] == 'who' and {c.kind for c in tt.cols()} >= {'shares', 'price', 'money', 'spct'}
    none = tt.trade_frame(df.drop(columns=['price']), None)         # no price filed: empty, never zero
    assert pd.isna(none.loc[0, 'price']) and pd.isna(none.loc[0, 'since']) and pd.isna(none.loc[0, 'now'])
    assert tt.trade_frame(pd.DataFrame()).empty


def test_the_kit_gallery_renders_every_template():
    from streamlit.testing.v1 import AppTest
    from test_ui_pages import APP_PATHS
    at = AppTest.from_string(APP_PATHS + """
from ui import theme
theme.inject()
from screens import kit_gallery
kit_gallery.render()
""", default_timeout=60)
    at.run()
    assert not at.exception, at.exception[0].value
    html = ' '.join(str(getattr(e, 'body', '')) for e in at.get('html')) + ' '.join(str(getattr(e, 'value', '')) for e in at.get('markdown'))
    for part in ('v4-kpi', 'v4-tile', 'v4-band', 'v4-empty', 'v4-heat', 'v4-chart', 'Specimen: placeholder numbers'):
        assert part in html, part
