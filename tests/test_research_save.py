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
