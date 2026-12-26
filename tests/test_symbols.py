"""A filing belongs to the company that used the symbol on the day (insiders_clean/symbols.py), and a share split twice keeps
its whole line (adjust.bridge_isins)."""
import pandas as pd

from insiders_clean import adjust, slim, symbols
from insiders_clean.securities import SecurityMaster, nse_list_frame


def px(symbol, isin, start, end, close=100.0, ex='NSE'):
    d = pd.bdate_range(start, end)
    return pd.DataFrame({'date': d, 'exchange': ex, 'symbol': symbol, 'isin': isin, 'series': 'EQ', 'open': close, 'high': close, 'low': close,
                         'close': close, 'prev_close': close, 'volume': 100, 'value': 1e6})


SPANS = symbols.spans(pd.concat([
    px('REUSED', 'INE111A01011', '2025-01-01', '2025-06-30'), px('NEWNAME', 'INE111A01011', '2025-07-01', '2026-01-30'),
    px('REUSED', 'INE222A01011', '2025-10-01', '2026-01-30'), px('GONE', 'INE333A01011', '2025-01-01', '2025-11-28'),
    px('NEWNAME', 'INE111A07999', '2025-07-01', '2026-01-30')]))      # its own bond, under the same symbol


def test_who_used_a_symbol_on_a_day():
    s = symbols.SymbolDays(SPANS)
    assert s.line('REUSED', pd.Timestamp('2025-03-03')) == 'INE111A01' and s.line('REUSED', pd.Timestamp('2025-12-01')) == 'INE222A01'
    assert s.line('NEWNAME', pd.Timestamp('2025-03-03')) == 'INE111A01'      # an old filing under the present symbol
    assert s.line('NOBODY', pd.Timestamp('2025-03-03')) is None and s.line('REUSED', pd.NaT) is None


def test_the_master_reads_the_day_first_and_todays_list_second():
    today = pd.DataFrame({'SYMBOL': ['REUSED', 'NEWNAME', 'QUIET'], 'NAME OF COMPANY': ['Second Ltd', 'First Ltd', 'Quiet Ltd'], ' SERIES': 'EQ',
                          ' ISIN NUMBER': ['INE222A01011', 'INE111A01011', 'INE444A01011']})
    m = SecurityMaster(nse_list=nse_list_frame(today))
    assert m.resolve('nse', 'REUSED', day=pd.Timestamp('2025-03-03')) == ('INE222A01011', 'symbol')
    m.use_symbol_days(SPANS)
    assert m.resolve('nse', 'REUSED', day=pd.Timestamp('2025-03-03')) == ('INE111A01011', 'symbol_on_the_day')
    assert m.resolve('nse', 'REUSED', day=pd.Timestamp('2025-12-01')) == ('INE222A01011', 'symbol')
    assert m.resolve('nse', 'GONE', day=pd.Timestamp('2025-11-03')) == ('INE333A01011', 'symbol_on_the_day')   # off today's list
    assert m.resolve('nse', 'QUIET', day=pd.Timestamp('2025-11-03')) == ('INE444A01011', 'symbol')              # no prices read
    assert m.resolve('nse', 'REUSED') == ('INE222A01011', 'symbol')


def test_a_share_that_split_twice_keeps_its_first_prices():
    a, b, c = 'INE555A01012', 'INE555A01020', 'INE555A01038'
    p = pd.concat([px('X', a, '2025-01-01', '2025-03-31', 1000.0), px('X', b, '2025-04-01', '2025-08-29', 200.0),
                   px('X', c, '2025-09-01', '2025-12-31', 100.0)], ignore_index=True)
    bridged, links = adjust.bridge_isins(p)
    assert adjust.final_isin(links) == {a: c, b: c}
    assert (bridged['isin'] == c).sum() == len(p) and (bridged['isin'] == b).sum() == len(p) - (p['isin'] == c).sum()
    acts = pd.DataFrame({'isin': [a, b], 'symbol': 'X', 'action_type': 'split', 'ex_date': pd.to_datetime(['2025-04-01', '2025-09-01']),
                         'subject': ['Face Value Split From Rs 10 To Rs 2', 'Face Value Split From Rs 2 To Re 1']})
    close, _, _, _ = slim.adjusted_and_raw(p, acts)
    assert close[c].notna().all() and close[c].round(6).eq(100.0).all()
