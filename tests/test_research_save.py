"""Prices from before UDiFF and the month files under research/ (scripts/research_save.py)."""
import io
from datetime import date

import pandas as pd
import pytest
import research_save as rs

from insiders_clean import prices

NSE = (b'SYMBOL,SERIES,OPEN,HIGH,LOW,CLOSE,LAST,PREVCLOSE,TOTTRDQTY,TOTTRDVAL,TIMESTAMP,TOTALTRADES,ISIN,\n'
       b'AAA,EQ,10,12,9,11,11,10,100,1100,10-FEB-2016,5,INE001A01012,\n'
       b'GOLD,EQ,10,12,9,11,11,10,100,1100,10-FEB-2016,5,INF001A01012,\n')
BSE = (b'SC_CODE,SC_NAME,SC_GROUP,SC_TYPE,OPEN,HIGH,LOW,CLOSE,LAST,PREVCLOSE,NO_TRADES,NO_OF_SHRS,NET_TURNOV,TDCLOINDI,ISIN_CODE\n'
       b'500001,AAA LTD    ,A ,Q,10,12,9,11,11,10,5,100,1100,,INE001A01012\n')


def test_old_layouts_read_alike_and_a_wrong_day_is_refused():
    n = prices.parse_old_bhav(NSE, 'NSE', date(2016, 2, 10))
    b = prices.parse_old_bhav(BSE, 'BSE', date(2017, 2, 8))
    assert list(n.columns) == list(b.columns)
    assert n.iloc[0][['symbol', 'close', 'prev_close', 'volume']].tolist() == ['AAA', 11, 10, 100]
    assert b.iloc[0]['symbol'] == '500001' and b.iloc[0]['date'] == pd.Timestamp('2017-02-08')
    with pytest.raises(ValueError):
        prices.parse_old_bhav(NSE, 'NSE', date(2016, 2, 11))


class R2:
    def __init__(self):
        self.o = {}

    def list_objects_v2(self, Bucket, Prefix, MaxKeys):
        return {'KeyCount': sum(k.startswith(Prefix) for k in self.o)}

    def put_object(self, Bucket, Key, Body):
        self.o[Key] = Body


def test_a_month_is_written_whole_or_not_at_all(monkeypatch):
    monkeypatch.setattr(rs, 'fetch', lambda s, url, sleep=None: NSE if 'cm10FEB2016' in url else None)
    r2 = R2()
    t = rs.save_months(r2, 'b', 'nse/prices', lambda d: rs.price_day(None, 'NSE', d), date(2016, 2, 1), date(2016, 2, 29))
    assert t['days'] == 1 and t['no_file'] == 20 and list(r2.o) == ['research/nse/prices/2016-02.parquet']
    got = pd.read_parquet(io.BytesIO(r2.o['research/nse/prices/2016-02.parquet']))
    assert got['symbol'].tolist() == ['AAA']      # the gold fund is not a company share

    def broken(d):
        raise RuntimeError('x')
    t = rs.save_months(r2, 'b', 'nse/prices', broken, date(2016, 2, 1), date(2016, 3, 2))
    assert t['already'] == 1 and len(t['failed_days']) == 2 and len(r2.o) == 1


def test_a_server_error_is_not_a_holiday():
    class S:
        def __init__(self, code, body=b'x', ctype='text/csv'):
            self.a = type('R', (), {'status_code': code, 'content': body, 'headers': {'Content-Type': ctype}})()

        def get(self, url, timeout):
            return self.a
    quiet = lambda s: None  # noqa: E731
    assert rs.fetch(S(404), 'u', quiet) is None and rs.fetch(S(200, b'<html>', 'text/html'), 'u', quiet) is None
    assert rs.fetch(S(200, b'A,B'), 'u', quiet) == b'A,B'
    with pytest.raises(RuntimeError):
        rs.fetch(S(503), 'u', quiet)
    with pytest.raises(rs.Blocked):
        rs.fetch(S(429), 'u', quiet)


def test_lines_run_together_in_the_exchanges_file_are_left_out_not_read():
    """BSE's file of 7 Feb 2022 as published: Shamrock's line breaks off inside Tiaan's, and a third share's tail stands alone."""
    import pytest

    from insiders_clean import prices
    head = ('SC_CODE,SC_NAME,SC_GROUP,SC_TYPE,OPEN,HIGH,LOW,CLOSE,LAST,PREVCLOSE,NO_TRADES,NO_OF_SHRS,NET_TURNOV,TDCLOINDI,ISIN_CODE,'
            'TRADING_DATE,FILLER2,FILLER3')
    good = '531246,PRIMA IND.  ,XT,Q,32.45,33.00,32.00,32.00,32.00,31.90,5,1115,36615.00,,INE723N01012,07-Feb-22,,'
    joined = ('531240,SHAMROCK IND,XT,Q,6.53,6.90,6.53,6.55,6.53,6.87,4,1060,6942.00,,INE540108,TIAANC      ,X ,Q,8.00,8.20,7.82,7.93,'
              '8.15,8.06,125,23356,186161.00,,INE864T01011,07-Feb-22,,')
    tail = '6010.00,,INE802B01019,07-Feb-22,,'
    df = prices.parse_old_bhav('\r\n'.join([head, joined, tail, good]).encode(), 'BSE', '2022-02-07')
    assert df['isin'].tolist() == ['INE723N01012'] and df['close'].tolist() == [32.0]
    assert df.attrs['broken_lines'] == [joined, tail]
    with pytest.raises(ValueError, match='do not have 18 fields'):
        prices.parse_old_bhav('\n'.join([head, *[tail] * 6, good]).encode(), 'BSE', '2022-02-07')


def test_an_nse_file_may_write_its_date_another_way_but_must_be_the_day_asked_for():
    import pytest

    from insiders_clean import prices
    head = 'SYMBOL,SERIES,OPEN,HIGH,LOW,CLOSE,LAST,PREVCLOSE,TOTTRDQTY,TOTTRDVAL,TIMESTAMP,TOTALTRADES,ISIN,'
    row = 'X,EQ,1,1,1,1,1,1,1,1,{},1,INE723N01012,'
    for text in ('13-JUL-2020', '13-Jul-20', '7/13/2020', '13/07/2020'):
        assert len(prices.parse_old_bhav(f'{head}\n{row.format(text)}'.encode(), 'NSE', '2020-07-13')) == 1
    for text in ('14-JUL-2020', '', 'nonsense'):
        with pytest.raises(ValueError, match='asked for 2020-07-13'):
            prices.parse_old_bhav(f'{head}\n{row.format(text)}'.encode(), 'NSE', '2020-07-13')


def test_this_years_actions_are_not_asked_again_within_the_week():
    from datetime import date, datetime, timedelta, timezone

    import research_save as rs

    class R2:
        age = timedelta(hours=1)

        def list_objects_v2(self, **k):
            return {'KeyCount': 1, 'Contents': [{'LastModified': datetime.now(timezone.utc) - self.age}]}

    class NSE:
        def corporate_actions(self, *a, **k):
            raise AssertionError('asked')
    y = date(date.today().year, 1, 1)
    assert rs.save_actions(R2(), 'b', y, y, nse=NSE()) == 0
    old = R2()
    old.age = timedelta(days=30)
    try:
        rs.save_actions(old, 'b', y, y, nse=NSE())
    except AssertionError as e:
        assert str(e) == 'asked'
    else:
        raise AssertionError('an old file must be asked for again')


def test_the_years_before_2016_are_kept_apart_and_a_file_without_isins_keeps_its_companies(monkeypatch):
    body = (b'SYMBOL,SERIES,OPEN,HIGH,LOW,CLOSE,LAST,PREVCLOSE,TOTTRDQTY,TOTTRDVAL,TIMESTAMP,\n'
            b'AAA,EQ,10,12,9,11,11,10,100,1100,10-FEB-2010,\nBOND,N1,10,12,9,11,11,10,100,1100,10-FEB-2010,\n')
    monkeypatch.setattr(rs, 'fetch', lambda s, url, sleep=None: body if 'cm10FEB2010' in url else None)
    r2 = R2()
    rs.save_months(r2, 'b', 'nse/prices', lambda d: rs.price_day(None, 'NSE', d), date(2010, 2, 1), date(2010, 2, 28))
    assert list(r2.o) == ['research/early/nse/prices/2010-02.parquet']
    got = pd.read_parquet(io.BytesIO(r2.o['research/early/nse/prices/2010-02.parquet']))
    assert got[['symbol', 'isin']].values.tolist() == [['AAA', '']]
    with pytest.raises(ValueError):                     # from 2012 a file without ISINs is not one we know
        prices.parse_old_bhav(body, 'NSE', date(2010, 2, 10))
    assert date(2012, 1, 7) in rs.month_days(date(2012, 1, 1), date(2012, 1, 31))['2012-01']        # a Saturday session
    assert date(2016, 1, 9) not in rs.month_days(date(2016, 1, 1), date(2016, 1, 31))['2016-01']


def test_an_index_file_dated_with_slashes_is_read_and_an_empty_day_is_an_error(monkeypatch):
    f = b'Index Name,Index Date,Open Index Value,High Index Value,Low Index Value,Closing Index Value\nCNX 500,09/07/2014,1,2,1,2\n'
    monkeypatch.setattr(rs, 'fetch', lambda s, url, sleep=None: f)
    assert rs.index_day(None, date(2014, 7, 9))['close'].tolist() == [2]
    with pytest.raises(ValueError):
        rs.index_day(None, date(2014, 7, 10))
