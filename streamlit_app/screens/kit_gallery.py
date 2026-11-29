"""The kit, specimen by specimen (28 Nov 2026; owner: "when the page redesign comes, have those sections ready as per benchmark").

A hidden page (`/kit`, not in the menu) that draws every section template with SPECIMEN numbers: placeholders for layout, never data, and
labelled so on the page. A redesign picks templates from here; docs/SITE_INVENTORY.md part 5 says which section of which page uses which.
"""
from __future__ import annotations

import pandas as pd

from ui import kit, trade_table, v4

SPECIMEN = 'Specimen: placeholder numbers for layout, not data.'


def render():
    import streamlit as st
    st.html(v4.head_html('Kit', 'The sections every page is built from', SPECIMEN,
                         meta_html='Hidden page. Each block below is one template; a page assembles them.'))
    st.html(v4.jump_html([('stats', 'Stat tiles'), ('dates', 'Key dates'), ('tabs', 'Tabs and table'), ('chart', 'Chart block'),
                          ('heat', 'Heatmap'), ('band', 'Band'), ('empty', 'Empty state')]))
    st.html(v4.question_html('A stat is never a bare number', 'The figure, the period before, and where it sits.', SPECIMEN, 'stats'))
    hist = [float(i) for i in range(1, 31)]
    cards = [v4.stat_html('Specimen net, 1 month', '₹0,000 Cr', 'up', prior=('Month before', '₹0,000 Cr'), status=v4.range_status(hist, 40)),
             v4.stat_html('Specimen net, 1 month', '₹0,000 Cr', '', prior=('Month before', '₹0,000 Cr'), status=v4.range_status(hist, 15)),
             v4.stat_html('Specimen, no history', '₹0,000 Cr', why_no_context='Only 6 days held, too few to compare.')]
    st.html(v4.kpis_html(cards))
    st.html(v4.question_html('A key date', 'What, when and how far.', SPECIMEN, 'dates'))
    st.html('<div class="v4-tiles">' + v4.key_date_html('Specimen results', '00 Mon 0000', 3, 'Company') + v4.key_date_html('Specimen close', '00 Mon 0000', 0)
            + v4.key_date_html('Specimen record date', '00 Mon 0000', -2) + '</div>')
    st.html(v4.question_html('Tabs with counts, then the one trade table', 'Shares, price, value, size and since are columns.', SPECIMEN, 'tabs'))
    pick = v4.tabs_with_counts('Specimen kinds', {'Insider buys': 2, 'Insider sells': 1, 'Deals': 0}, 'kit_tabs')
    st.html(v4.sort_note(2, 2, 'value'))
    df = pd.DataFrame({'broadcast_date': ['2026-01-01', '2026-01-02'], 'company': ['Specimen A', 'Specimen B'], 'person_name': ['Person A', 'Person B'],
                       'person_role': ['promoter', 'director'], 'side': ['BUY', 'BUY'], 'quantity': [1000, 250], 'price': [100.0, 400.0],
                       'value': [1e5, 1e5], 'pct_of_mcap': [0.01, 0.02]})
    kit.table(trade_table.trade_frame(df), trade_table.cols(), limit=10, key='kit_trades', empty_text='No rows.')
    st.html(v4.question_html('A chart block', 'Caption pair, source, method link and the table behind it.', SPECIMEN, 'chart'))
    bars = ''.join(f'<rect x="{i * 22}" y="{60 - h}" width="16" height="{h}" fill="currentColor"/>' for i, h in enumerate([10, 25, 18, 40, 32]))
    st.markdown(v4.chart_block_html('Specimen flows', 'What the bars are.', 'Taller is more.', 'Specimen source',
                                    f'<svg viewBox="0 0 120 64" width="240" height="128" role="img" aria-label="Specimen bars">{bars}</svg>',
                                    v4.table_html([('a', 'Day', 'l'), ('b', 'Value', 'r')], [{'a': 'Specimen', 'b': '0,000'}]), '/method'), unsafe_allow_html=True)
    st.html(v4.workings_html('How the figure is made.', 'Which data.', 'What to read it with.'))
    st.html(v4.question_html('A heatmap', 'Rows by columns, shaded by size, signed by sign.', SPECIMEN, 'heat'))
    st.html(v4.heat_html(['Specimen A', 'Specimen B'], ['1M', '3M', '6M'], [[120.0, -40.0, None], [10.0, 80.0, -90.0]]))
    st.html(v4.question_html('A band', 'A value on its line, with its usual range shaded.', SPECIMEN, 'band'))
    st.html(v4.band_html(62, 0, 100, usual=(35, 70), label='Specimen'))
    st.html(v4.question_html('An empty state', 'What is missing and why; never a zero.', SPECIMEN, 'empty'))
    st.html(v4.empty_html('No specimen rows', 'Their source is not loaded for this period.', 'It arrives a day late.'))
    st.html(v4.footer_html([('glossary', 'Glossary'), ('method', 'Method')], SPECIMEN))
