"""Daily prices from the exchanges' UDiFF bhavcopy files (NSE and BSE share one layout).

Checked against real files on 09 Oct 2026: both exchanges serve the same 34-column CSV for 2025-01-15 and
2026-10-08. Prices here are as printed on the day: never adjusted.
"""
from __future__ import annotations

import io
import zipfile

import pandas as pd

COLUMNS = ['date', 'exchange', 'isin', 'symbol', 'series', 'name', 'instrument_id', 'open', 'high', 'low',
           'close', 'last', 'prev_close', 'settle', 'volume', 'value', 'trades']
_MAP = {'TradDt': 'date', 'Src': 'exchange', 'ISIN': 'isin', 'TckrSymb': 'symbol', 'SctySrs': 'series',
        'FinInstrmNm': 'name', 'FinInstrmId': 'instrument_id', 'OpnPric': 'open', 'HghPric': 'high',
        'LwPric': 'low', 'ClsPric': 'close', 'LastPric': 'last', 'PrvsClsgPric': 'prev_close',
        'SttlmPric': 'settle', 'TtlTradgVol': 'volume', 'TtlTrfVal': 'value', 'TtlNbOfTxsExctd': 'trades'}
_NUM = ['open', 'high', 'low', 'close', 'last', 'prev_close', 'settle', 'volume', 'value', 'trades']


def csv_bytes(body: bytes) -> bytes:
    """The CSV inside a zip, or the bytes themselves when already a CSV."""
    if body[:2] == b'PK':
        with zipfile.ZipFile(io.BytesIO(body)) as z:
            names = [n for n in z.namelist() if n.lower().endswith('.csv')]
            if len(names) != 1:
                raise ValueError(f'expected one CSV in the zip, found {names}')
            return z.read(names[0])
    return body


def parse_udiff(body: bytes, exchange: str | None = None) -> pd.DataFrame:
    """Parse one day's file into `COLUMNS`. Raises ValueError if the layout is not UDiFF equity."""
    raw = pd.read_csv(io.BytesIO(csv_bytes(body)), dtype=str, keep_default_na=False)
    missing = [c for c in _MAP if c not in raw.columns]
    if missing:
        raise ValueError(f'not a UDiFF file, missing columns: {missing}')
    df = raw[list(_MAP)].rename(columns=_MAP)
    if exchange:
        df['exchange'] = exchange.upper()
    df['date'] = pd.to_datetime(df['date'], format='%Y-%m-%d', errors='coerce')
    for c in _NUM:
        df[c] = pd.to_numeric(df[c].str.replace(',', '', regex=False).replace('', pd.NA), errors='coerce')
    for c in ('isin', 'symbol', 'series', 'name', 'instrument_id'):
        df[c] = df[c].str.strip()
    return df[COLUMNS]


# The files before UDiFF (July 2024 and earlier), read on real files 26 Dec 2026: NSE's cm{DDMMMYYYY}bhav.csv and BSE's
# EQ_ISINCODE_{DDMMYY}.CSV. BSE's carries no date in some years, so the day asked for is written; NSE's own is checked.
_OLD = {'NSE': {'symbol': 'symbol', 'series': 'series', 'tottrdqty': 'volume', 'tottrdval': 'value', 'prevclose': 'prev_close'},
        'BSE': {'sc_code': 'symbol', 'sc_group': 'series', 'sc_name': 'name', 'isin_code': 'isin', 'no_of_shrs': 'volume',
                'net_turnov': 'value', 'prevclose': 'prev_close'}}


MAX_BROKEN_LINES = 5
OLD_DATES = ('%d-%b-%Y', '%d-%b-%y', '%d-%m-%Y', '%d/%m/%Y', '%m/%d/%Y', '%d-%m-%y', '%d/%m/%y', '%m/%d/%y', '%Y-%m-%d')


def _whole_lines(text: bytes) -> tuple[bytes, list[str]]:
    """(the file without its broken lines, those lines). Three BSE files of 2022 (7 Feb, 15 Jul, 22 Jul) are published with
    lines run into each other: which figure belongs to which share cannot be known, so such a line is left out, never read."""
    lines = [x for x in text.splitlines() if x.strip()]
    n = lines[0].count(b',') if lines else 0
    broken = [x for x in lines if x.count(b',') != n]
    if len(broken) > MAX_BROKEN_LINES:
        raise ValueError(f'{len(broken)} of {len(lines)} lines do not have {n + 1} fields')
    return b'\n'.join(x for x in lines if x.count(b',') == n), [x.decode('latin1') for x in broken]


def parse_old_bhav(body: bytes, exchange: str, day, no_isin: bool = False) -> pd.DataFrame:
    """One day's file from before UDiFF, in the columns both layouts share. Raises ValueError on an unknown layout, a
    file dated another day or one with more than MAX_BROKEN_LINES broken lines; fewer are left out and named in
    `.attrs['broken_lines']`. `no_isin`: NSE's files before mid-2011 have no ISIN column; it is left blank, never guessed."""
    exchange = exchange.upper()
    text, broken = _whole_lines(csv_bytes(body))
    raw = pd.read_csv(io.BytesIO(text), dtype=str, keep_default_na=False)
    raw.columns = [c.strip().lower() for c in raw.columns]
    df = raw.rename(columns=_OLD[exchange])
    need = ['isin', 'symbol', 'series', 'open', 'high', 'low', 'close', 'prev_close', 'volume', 'value']
    if no_isin and 'isin' not in df.columns:
        df['isin'] = ''
    missing = [c for c in need if c not in df.columns]
    if missing:
        raise ValueError(f'not a {exchange} price file from before UDiFF, missing columns: {missing}')
    day = pd.Timestamp(day).normalize()
    if exchange == 'NSE' and len(df):
        # '13-JUL-2020' in nearly every file; 13 Jul 2020's is written another way. Any of these, if it is the day asked for.
        printed = df['timestamp'].str.strip().iloc[0]
        if not any(pd.to_datetime(printed, format=f, errors='coerce') == day for f in OLD_DATES):
            raise ValueError(f'file dated {printed!r}, asked for {day:%Y-%m-%d}')
    df = df[need].copy()
    for c in ('isin', 'symbol', 'series'):
        df[c] = df[c].str.strip()
    for c in need[3:]:
        df[c] = pd.to_numeric(df[c].str.replace(',', '', regex=False).replace('', pd.NA), errors='coerce')
    df.insert(0, 'exchange', exchange)
    df.insert(0, 'date', day)
    df.attrs['broken_lines'] = broken
    return df


# The UDiFF columns `COLUMNS` does not take (owner, 21 Nov 2026: every raw field reaches a table): BizDt, Sgmt,
# FinInstrmTp, XpryDt, FininstrmActlXpryDt, StrkPric, OptnTp, UndrlygPric, OpnIntrst, ChngInOpnIntrst, SsnId,
# NewBrdLotQty, Rmks, Rsvd1-4, and any column a later file adds. Their own table, not the price layer: the price
# layer is read whole by the nightly price steps (scripts/precompute_slim.py loads every month), and 17 more text
# columns there would multiply its memory for fields no step reads. One row per file line (`line`, from 0), the
# price layer's key beside it, every value as printed (text).
UDIFF_EXTRA_KEY = 'prices/udiff_extra/{exchange}/{month}.parquet'
UDIFF_EXTRA_ID = ['date', 'exchange', 'line']


def udiff_extra(body: bytes, exchange: str | None = None) -> pd.DataFrame:
    """The columns of one day's UDiFF file that parse_udiff leaves out, with the key it keeps."""
    raw = pd.read_csv(io.BytesIO(csv_bytes(body)), dtype=str, keep_default_na=False)
    missing = [c for c in _MAP if c not in raw.columns]
    if missing:
        raise ValueError(f'not a UDiFF file, missing columns: {missing}')
    key = parse_udiff(body, exchange)[['date', 'exchange', 'isin', 'symbol', 'series']]
    extra = raw[[c for c in raw.columns if c not in _MAP]]
    return pd.concat([key, pd.DataFrame({'line': range(len(raw))}), extra.reset_index(drop=True)], axis=1)


def validate_day(df: pd.DataFrame) -> dict:
    """Counts of rows that break basic sanity; the rows stay, the report says what was seen."""
    traded = df['volume'].fillna(0) > 0
    bad_range = traded & ((df['high'] < df['low']) | (df['close'] > df['high']) | (df['close'] < df['low']))
    return {'rows': int(len(df)), 'unreadable_date': int(df['date'].isna().sum()),
            'no_isin': int((df['isin'] == '').sum()), 'no_close': int(df['close'].isna().sum()),
            'nonpositive_close': int((df['close'] <= 0).sum()), 'range_inconsistent': int(bad_range.sum()),
            'duplicate_key': int(df.duplicated(['isin', 'symbol', 'series']).sum())}
