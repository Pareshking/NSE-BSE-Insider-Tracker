"""The chart period tabs (streamlit_app/screens/period_logic.py; owner, 24 Dec 2026: "Can we have 1D, 1W, Month, quarter,
YTD etc views"): what each period adds up, when it is not offered, and the two pages redrawing on a tab."""
from __future__ import annotations

import sys
from datetime import date

import pandas as pd
import pytest
from conftest import ROOT
from streamlit.testing.v1 import AppTest
from test_dashboard import site as dash_site  # noqa: F401
from test_foreign_investors import site as fpi_site  # noqa: F401
from test_ui_pages import APP_PATHS, data_dir  # noqa: F401

sys.path.insert(0, str(ROOT / 'streamlit_app'))

from screens import dashboard as D  # noqa: E402
from screens import funds_logic as fl  # noqa: E402
from screens import period_logic as pl  # noqa: E402
from ui import dates  # noqa: E402

T = pd.Timestamp


def sectors(last='2026-12-15', n=29, drop=(), restate=None):
    """`n` fortnights to `last`: Banks +10 and IT -1 each, with the Grand Total row; `restate`: {end: Banks as reprinted}."""
    ends, d = [], T(last)
    for _ in range(n):
        ends.append(d)
        d = d.replace(day=1) - pd.Timedelta(days=1) if d.day <= 15 else d.replace(day=15)
    rows = []
    for i, e in enumerate(ends):
        if e in {T(x) for x in drop}:
            continue
        prev = ends[i + 1] if i + 1 < len(ends) else None
        for s, v in (('Banks', 10.0), ('IT', -1.0), ('Grand Total', 9.0)):
            again = (restate or {}).get(str(prev.date()), v) if prev is not None and s == 'Banks' else v
            rows.append({'fortnight_end': e, 'sector': s, 'net_equity_cr': v, 'prev_period_end': prev,
                         'prev_net_equity_cr': again if prev is not None else None})
    return pd.DataFrame(rows)


def test_fortnights_of_each_period():
    assert pl.fortnight_ends('2026-12-15', 'fn') == [T('2026-12-15')]
    assert pl.fortnight_ends('2026-12-15', '1m') == [T('2026-11-30'), T('2026-12-15')]
    ytd = pl.fortnight_ends('2026-12-15', 'ytd')
    assert ytd[0] == T('2026-01-15') and len(ytd) == 23
    assert pl.fortnight_ends('2026-03-31', '1m') == [T('2026-03-15'), T('2026-03-31')]
    assert pl.fortnight_ends('2028-03-15', '1m')[0] == T('2028-02-29')        # a leap February


def test_sector_window_adds_fortnights_without_the_grand_total():
    w = pl.sector_window(sectors(), '3m')
    assert w['x'].to_dict('records') == [{'sector': 'Banks', 'net_equity_cr': 60.0}, {'sector': 'IT', 'net_equity_cr': -6.0}]
    assert (w['start'], w['end'], w['held']) == (T('2026-09-16'), T('2026-12-15'), 6)
    assert pl.sector_span(w) == '16 Sep to 15 Dec 2026, 6 fortnights added up'
    assert pl.sector_span(pl.sector_window(sectors(), 'fn')) == '01 Dec to 15 Dec 2026'
    assert pl.sector_span(pl.sector_window(sectors(), '1y')).startswith('16 Dec 2025 to 15 Dec 2026')


def test_a_fortnight_is_read_as_the_next_report_restated_it():
    w = pl.sector_window(sectors(restate={'2026-11-30': 14.0}), '1m')
    assert w['x'].set_index('sector').loc['Banks', 'net_equity_cr'] == 24.0    # 14 restated, 10 latest


def test_a_missing_fortnight_is_named_and_a_short_history_is_not_offered():
    w = pl.sector_window(sectors(drop=['2026-10-31']), '3m')
    assert w['held'] == 5 and '5 fortnights added up; 1 of 6 not held (to 31 Oct 2026)' in pl.sector_span(w)
    assert list(pl.sector_periods(sectors())) == ['fn', '1m', '3m', '6m', 'ytd', '1y']
    assert list(pl.sector_periods(sectors(n=7))) == ['fn', '1m', '3m']
    assert pl.sector_periods(pd.DataFrame()) == {} and pl.sector_window(None) is None


def test_the_fortnight_is_what_the_page_showed_before():
    f = sectors(restate={'2026-11-30': 14.0})
    _, x = D.fpi_sectors(f)
    assert pl.sector_window(f, 'fn')['x']['net_equity_cr'].tolist() == x['net_equity_cr'].tolist()


def days(start='2025-10-08', end='2026-12-23', v=1.0):
    d = pd.bdate_range(start, end)
    return pd.DataFrame({'date': d, 'net_cr': v})


def test_flow_buckets_keep_every_rupee_and_match_the_monthly_figures():
    d = days()
    for g in pl.GRAINS:
        assert pl.flow_buckets(d, g)['net_cr'].sum() == len(d)
    assert pl.flow_buckets(d, 'month')['net_cr'].tolist() == D.flow_months(d)['net_cr'].tolist()
    w = pl.flow_buckets(d, 'week').iloc[-1]
    assert w['start'] == T('2026-12-21') and w['net_cr'] == 3 and w['label'] == '21 Dec'      # Monday to Wednesday so far
    q = pl.flow_buckets(d, 'quarter')
    assert q['label'].tolist()[-1] == 'Oct–Dec 26'
    assert pl.when_text(q['start'].iloc[-1], 'quarter') == 'in Oct–Dec 26 so far'
    assert pl.part_first(d, q) == T('2025-10-08')                                             # the first bar is a part quarter
    m = pl.cut_buckets(pl.flow_buckets(d, 'month').assign(series='x'), 'month')
    assert len(m) == 12 and pl.part_first(d, m) is None


def test_only_the_bar_the_data_starts_inside_is_marked_part():
    d = days()
    q = pl.flow_buckets(d, 'quarter')
    assert q['part'].tolist() == [True] + [False] * (len(q) - 1) and q['first'].iloc[0] == T('2025-10-08')
    late = d[d['date'] >= '2026-11-18']   # DIIs: kept from 18 Nov
    m = pl.flow_buckets(late, 'month')
    assert m['label'].tolist() == [pl.bucket_label(T('2026-11-01'), 'month'), pl.bucket_label(T('2026-12-01'), 'month')]
    assert m['part'].tolist() == [True, False]
    assert not pl.flow_buckets(late, 'day')['part'].any() and not pl.flow_buckets(late, 'week')['part'].any()
    assert not pl.flow_buckets(d[d['date'] >= '2026-06-03'], 'month')['part'].any()   # a few days late: a weekend or holiday
    assert 'part of its month' in pl.part_note(m, 'month') and pl.part_note(m[~m['part']], 'month') == ''
    # the mark reaches the chart, and only that bar's
    c = D.flows_chart(m.assign(series='DIIs (NSE)')).to_dict()
    enc = c['layer'][0]['encoding']
    assert enc['fillOpacity']['condition']['test'] == enc['strokeWidth']['condition']['test'] == 'datum.part'
    assert enc['stroke']['scale'] == enc['color']['scale'] and enc['stroke']['legend'] == enc['color']['legend']   # one legend; None on either hides both
    assert enc['color']['legend']['columns'] == {'expr': 'width < 340 ? 2 : 0'}   # two rows on a phone
    assert c['layer'][0]['mark']['size'] == {'expr': "min(14, bandwidth('xOffset'))"}   # capped at its slot: no overlap on a phone
    rows = [r for v in c['datasets'].values() for r in v if 'covers' in r]
    assert [r['part'] for r in rows] == [True, False] and rows[0]['covers'].startswith('18 Nov 2026 to')


def test_period_nets_end_on_the_last_day_and_leave_out_what_the_data_does_not_reach():
    n = {r['label']: r for r in pl.period_nets(days())}
    assert list(n) == ['1D', '1W', '1M', '3M', '6M', 'YTD', '1Y']
    assert n['1D']['net_cr'] == 1 and n['1W']['net_cr'] == 5
    assert n['YTD']['start'] == T('2026-01-01') and n['YTD']['days'] == len(pd.bdate_range('2026-01-01', '2026-12-23'))
    assert [r['label'] for r in pl.period_nets(days('2026-09-01'))] == ['1D', '1W', '1M', '3M']
    assert pl.period_nets(None) == []


def test_ytd_preset_starts_on_1_january_and_never_before_the_data():
    assert dates.preset_range('ytd', date(2025, 10, 8), date(2026, 11, 19)) == (date(2026, 1, 1), date(2026, 11, 19))
    assert dates.preset_range('ytd', date(2025, 10, 8), date(2025, 12, 31)) == (date(2025, 10, 8), date(2025, 12, 31))
    assert dates.from_query({'range': 'ytd'}, '2025-10-08', '2026-11-19').preset == 'ytd'


def test_fund_window_adds_rupees_not_houses():
    s = pd.DataFrame([{'month': m, 'isin': i, 'name': i, 'active_net_cr': v} for m, i, v in (
        ('2026-09', 'A', 5.0), ('2026-10', 'A', -2.0), ('2026-11', 'A', 4.0), ('2026-11', 'B', None), ('2026-08', 'A', 99.0))])
    w = pl.fund_window(s, ['2026-09', '2026-10', '2026-11']).set_index('isin')
    assert w.loc['A', 'active_net_cr'] == 7.0 and (w.loc['A', 'months_bought'], w.loc['A', 'months_sold']) == (2, 1)
    assert pd.isna(w.loc['B', 'active_net_cr'])                                               # no value stays blank, not zero
    assert D.mf_month_lists(w.reset_index())[0]['isin'].tolist() == ['A']
    assert fl.range_months('YTD', '2026-11') == 11 and fl.range_months('3 months', '2026-11') == 3


def test_holding_moves_compare_filed_percentages_and_leave_out_the_unfiled():
    mv = pd.DataFrame({'isin': ['A', 'B'], 'fpi': [12.0, 5.0], 'fpi_change_pts': [1.0, -1.0], 'market_cap': [1e11, 1e11], 'approx_cr': [0.0, 0.0]})
    sh = pd.DataFrame({'isin': ['A', 'A'], 'quarter_end': ['2025-09-30', '2026-03-31'], 'fpi_pct': [9.0, 10.5]})
    y = pl.holding_moves(mv, sh, '2026-09-30', 4)
    assert y['isin'].tolist() == ['A'] and y['fpi_change_pts'].iloc[0] == 3.0 and y['approx_cr'].iloc[0] == pytest.approx(300.0)
    assert pl.holding_moves(mv, sh, '2026-09-30', 1) is mv
    assert list(pl.holding_periods(mv, sh, '2026-09-30')) == [1, 2, 4]                         # half of the companies: enough
    assert list(pl.holding_periods(mv, sh, '2026-09-30', share=0.6)) == [1]


def test_sast_kpi_makes_no_comparison_before_the_product_window():
    from test_dashboard import REF, sast
    assert D.sast_kpi(sast(), REF, 30)['before'] is not None
    assert D.sast_kpi(sast(), REF, 365)['before'] is None


def _app(monkeypatch, root, module):
    import streamlit as st
    st.cache_data.clear()
    st.cache_resource.clear()
    monkeypatch.setenv('INSIDERS_LOCAL_DATA', str(root))
    at = AppTest.from_string(APP_PATHS + f"""
from ui import theme
theme.inject()
from screens import {module}
{module}.render()
""", default_timeout=90)
    at.run()
    assert not at.exception, at.exception[0].value
    return at


def _html(at):
    return ' '.join(str(getattr(e, 'body', '')) for e in at.get('html'))


def _press(at, key, value):
    next(w for w in at.get('segmented_control') if w.key == key).set_value(value)
    at.run()
    assert not at.exception, at.exception[0].value
    h = _html(at)
    assert 'could not be drawn' not in h
    return h


@pytest.fixture(scope='module')
def long_flows():
    return days().assign(source='nsdl', segment='equity', category='fpi', buy_cr=2.0, sell_cr=1.0)


def test_foreign_investors_tabs_change_the_answer_and_the_dates(fpi_site, long_flows, monkeypatch, tmp_path):  # noqa: F811
    import shutil
    root = tmp_path / 'site'
    shutil.copytree(fpi_site, root)
    cur = root / 'clean' / 'current'
    sectors().to_parquet(cur / 'fpi_sector_flows.parquet')
    long_flows.to_parquet(cur / 'market_flows.parquet')
    at = _app(monkeypatch, root, 'foreign_investors')
    h = _html(at)
    assert '16 Nov to 15 Dec 2026, 2 fortnights added up' in h and 'in December so far' in h and 'Net over each period to 23 Dec 2026' in h
    assert 'other primary buying included, so it is not the exchange-only figure above' in h
    assert '01 Dec to 15 Dec 2026 (NSDL' in _press(at, 'fi_sector_span', 'fn')
    assert '01 Jan to 15 Dec 2026, 23 fortnights added up' in _press(at, 'fi_sector_span', 'ytd')
    assert 'in the week from 21 Dec so far' in _press(at, 'fi_flow_grain', 'week')
    for code in ('1w', '3m', 'ytd', '1y'):
        _press(at, 'fi_deal_span', code)


def test_dashboard_tabs_redraw_without_error(dash_site, long_flows, monkeypatch, tmp_path):  # noqa: F811
    import shutil
    root = tmp_path / 'site'
    shutil.copytree(dash_site, root)
    cur = root / 'clean' / 'current'
    sectors().to_parquet(cur / 'fpi_sector_flows.parquet')
    long_flows.to_parquet(cur / 'market_flows.parquet')
    s = pd.read_parquet(cur / 'mf_stock_month.parquet')
    s = pd.concat([s[s['month'] == s['month'].max()].assign(month=m) for m in ('2026-08', '2026-09', '2026-10')], ignore_index=True)
    s.to_parquet(cur / 'mf_stock_month.parquet')
    at = _app(monkeypatch, root, 'dashboard')
    for g in pl.GRAINS:
        assert 'a ' + g in _press(at, 'dash_flow_grain', g)
    assert '6 fortnights added up' in _press(at, 'dash_sector_span', '3m')
    h = _press(at, 'dash_fund_span', '3 months')
    assert 'August 2026 to October 2026 month-ends added up' in h and 'Months + / −' in h
    assert 'this year' in _press(at, 'dashboard_preset', 'ytd')
