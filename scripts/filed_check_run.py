"""The nightly check of the trades and pledges read from filings against the exchanges' own data (insiders_clean/filed_check.py).
`run` is the last step of same_day_filings.py; `FILED_CHECK` in Clean peek prints it and writes nothing. Companies, days and figures only: the logs are public."""
from __future__ import annotations

from insiders_clean import filed_check

CHECK_KEY = 'clean/current/filed_check.parquet'


def run(r2, stakes, pledges):
    from clean_writer import read_parquet
    get = lambda t: read_parquet(r2, f'clean/current/{t}.parquet')  # noqa: E731
    first = min((d.min() for d in (stakes['trade_date_to'] if len(stakes) else None, pledges['event_from'] if len(pledges) else None) if d is not None), default=None)
    trades, events = filed_check.data(get('insider_trades'), get('sast'), get('bse_sast'), get('depository_trades'), (get('encumbrances'), get('bse_encumbrances')), since=first)
    return filed_check.compare(stakes, pledges, trades, events)


def show(checked) -> None:
    x = checked[checked['result'].eq('differs')]
    print(f'\n== read from filings beside the exchanges\' data: {filed_check.counts(checked)}')
    print(x[['symbol', 'filed', 'kind', 'side', 'shares', 'day', 'what', 'source', 'data_shares', 'data_side', 'data_day', 'data_market', 'from_scan']].to_string(index=False, max_rows=None) if len(x) else 'no difference')


def peek(r2) -> None:
    from clean_writer import read_parquet
    show(c := run(r2, *(read_parquet(r2, f'clean/current/{t}.parquet') for t in ('filed_stakes', 'filed_pledges'))))
    print(c[c['result'].eq('same')].groupby(['kind', 'source']).size().to_string())
    old = c[c['result'].eq('waiting') & c['filed'].lt(c['filed'].max() - __import__('pandas').Timedelta(days=5))]
    print('\nwaiting more than five days\n', old[['symbol', 'filed', 'kind', 'side', 'shares', 'day', 'from_scan']].to_string(index=False, max_rows=None))
