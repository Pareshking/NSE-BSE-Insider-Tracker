"""Public shareholders over 1% of BSE-only companies (owner, 11 Dec 2026: build it, reference data only): NSE's parser
on BSE's inline XBRL (the three real filings of tests/fixtures/bse/), the nightly batch and clean table beside the
promoter group, the catch-up from the XBRLs already kept in raw_v2 with no BSE call, NSE's filing winning for a company
NSE's table holds, and the site reading both tables as one."""
from __future__ import annotations

import gzip
import hashlib
import io
import sys
from datetime import date, datetime, timezone

import pandas as pd
from conftest import ROOT
from test_bse_meetings_shareholding import SHP, xbrl
from test_raw_store import OnceR2

from collectors.bse import events, parsers
from collectors.nse_events import parsers as nse_parsers
from insiders_clean.raw_store import RawStore


def holders_of(code):
    return nse_parsers.parse_shp_public_holders(parsers.ixbrl_facts(xbrl(code).decode()))


def test_nse_parser_reads_bse_inline_xbrl_holders_as_filed():
    h, check = holders_of('542910')   # Valencia Nutrition, 30 Sep 2026
    assert check['check'] == 'ok' and check['holders'] == 4
    by = {r['holder_name_filed']: r for r in h}
    assert by['FARUKBHAI GULAMBHAI PATEL']['shares'] == 651000 and by['FARUKBHAI GULAMBHAI PATEL']['pct_of_company'] == 3.2812
    assert by['MANISH KANTILAL HARIA']['type'] == 'other_public'
    h, check = holders_of('500014')   # Utique Enterprises: a category row is a total, not a holder
    assert check == {'holders': 3, 'category_rows': 1, 'unmapped': {}, 'over_category': {}, 'check': 'ok'}
    assert {r['holder_name_filed'] for r in h} >= {'ADRIA ENTERPRISES PRIVATE LIMITED'}
    assert holders_of('542117')[1]['holders'] == 12


def table(r2) -> pd.DataFrame:
    return pd.read_parquet(io.BytesIO(r2.objects['clean/current/bse_public_holders.parquet']))


def test_nightly_reads_holders_with_the_members_and_writes_a_batch_and_the_table(master):
    from test_archive_and_writer import FakeR2
    r2, bse = FakeR2(), SHP()
    events.run(events.Store(r2), bse, date(2026, 10, 12), ('shareholding',), start=date(2025, 10, 8),
               master=master, max_xbrl=2, now=datetime(2026, 10, 12, 18, 0), log=lambda *_: None)
    rep = events.run(events.Store(r2), bse, date(2026, 10, 12), ('shareholding',), master=master, max_xbrl=50,
                     now=datetime(2026, 10, 13, 18, 0), log=lambda *_: None)
    assert rep['streams']['shareholding']['public_holders_parse'] == {'ok': 1}   # the second filing of the two read
    t = table(r2)
    assert set(t['symbol']) == {'542910', '542117'} and len(t) == 4 + 12   # the two filings read
    v = t[t['symbol'] == '542910']
    assert set(v['isin']) == {'INE08RT01016'} and set(v['exchange']) == {'bse'}
    assert v.iloc[0]['holder_key'] == 'farukbhai-gulambhai-patel'
    assert sum(k.startswith(events.HOLDER_BATCHES) for k in r2.objects) >= 1
    assert rep['public_holders']['rows_written'] == 16


def keep_raw(raw, code, url):
    body = xbrl(code)
    raw.put('bse', 'shareholding_xbrl', gzip.compress(body, 9, mtime=0), url=url, status=200,
            params={'stored_as': 'gzip', 'sha256_as_sent': hashlib.sha256(body).hexdigest()},
            content_type='application/gzip', covers={'bse_code': code})


def archived(r2, rows):
    buf = io.BytesIO()
    pd.DataFrame(rows).to_parquet(buf, index=False)
    r2.objects[f'{events.prefix("shareholding")}2026.parquet'] = buf.getvalue()


def row(eid, code, url, status='ok', left=None):
    return {'event_id': eid, 'record_id': f'{code}:1', 'symbol': code, 'bse_code': code, 'isin': None,
            'company': code, 'quarter_end': '2026-09-30', 'submission_date': '2026-10-12', 'xbrl_url': url,
            'xbrl_status': status, 'left_to_nse': left, 'first_seen': '2026-10-12', 'last_seen': '2026-10-12'}


def test_catch_up_from_kept_raw_makes_no_bse_call_and_counts_what_it_could_not_read(master):
    r2 = OnceR2()
    raw = RawStore(r2, bucket='b', collector='test', clock=lambda: datetime(2026, 10, 12, 16, 0, tzinfo=timezone.utc))
    keep_raw(raw, '542910', 'u1')
    keep_raw(raw, '500014', 'u3')
    archived(r2, [row('e1', '542910', 'u1'), row('e2', '542117', 'u2'),            # e2: no raw copy kept
                  row('e3', '500014', 'u3'), row('e4', '533267', 'u4', 'on_nse', 'nse_symbol'),   # left to NSE
                  row('e5', '999999', 'u5', 'pending')])                         # never read: not caught up
    store = events.Store(r2)
    stats: dict = {}
    assert events.holders_from_raw_main(store, True, '2026-12-11', print=lambda *_: None) == 0
    assert 'clean/current/bse_public_holders.parquet' not in r2.objects          # the dry run writes nothing
    report = {'notes': []}
    events.run_shareholding(store, None, lambda: master, False, 0, stats, report, '2026-12-11',
                            datetime(2026, 12, 11, 6, 0), False, holders_from_raw_only=True)
    c = stats['holders_from_raw']
    assert (c['filings_read_here'], c['with_raw'], c['no_raw_record']) == (3, 2, 1)
    assert c['holders_found'] == 4 + 3 and c['companies_with_a_holder'] == 2
    assert stats['public_holders_parse'] == {'ok': 2}
    # Utique (500014) has an NSE symbol in the master, so its rows are keyed by it, as every BSE table's (add_identity)
    assert set(table(r2)['symbol']) == {'542910', 'APPLEIND'}


def test_a_changed_raw_blob_is_not_read(master):
    r2 = OnceR2()
    raw = RawStore(r2, bucket='b', collector='test', clock=lambda: datetime(2026, 10, 12, 16, 0, tzinfo=timezone.utc))
    body = xbrl('542910')
    raw.put('bse', 'shareholding_xbrl', gzip.compress(body, 9, mtime=0), url='u1', status=200,
            params={'stored_as': 'gzip', 'sha256_as_sent': '0' * 64}, content_type='application/gzip')
    archived(r2, [row('e1', '542910', 'u1')])
    stats: dict = {}
    events.holders_from_raw(events.Store(r2), stats, '2026-12-11')
    assert stats['holders_from_raw']['raw_hash_mismatch'] == 1 and stats['holders_from_raw']['with_raw'] == 0


def test_a_company_nse_now_holds_is_left_to_nse(master):
    r2 = OnceR2()
    store = events.Store(r2)
    h, check = holders_of('542910')
    from insiders_clean import public_holders as ph
    batch = [ph.holder_rows(h, row('e1', '542910', 'u1'), check['check'], None, '2026-12-11')]
    entry = events.write_public_holders(store, batch, master, datetime(2026, 12, 11, 6, 0),
                                        nse_isins=frozenset({'INE08RT01016'}))
    assert entry['left_to_nse'] == 4 and entry['rows_written'] == 0


def test_site_reads_nse_and_bse_holders_as_one_table(tmp_path, monkeypatch):
    for p in (str(ROOT / 'streamlit_app'), str(ROOT)):
        if p not in sys.path:
            sys.path.insert(0, p)
    from data import store
    cur = tmp_path / 'clean' / 'current'
    cur.mkdir(parents=True)
    cols = dict(quarter_end=pd.to_datetime(['2026-09-30']), type=['hni'], shares=[1.0], pct_of_company=[1.5])
    pd.DataFrame(dict(isin=['INE154A01025'], symbol=['ITC'], holder_name=['A'], holder_key=['a'], **cols)) \
        .to_parquet(cur / 'public_holders.parquet')
    pd.DataFrame(dict(isin=['INE08RT01016'], symbol=['542910'], holder_name=['B'], holder_key=['b'],
                      exchange=['bse'], xbrl_url=['u'], **cols)).to_parquet(cur / 'bse_public_holders.parquet')
    monkeypatch.setattr(store, '_local', lambda: tmp_path)
    monkeypatch.setattr(store, 'universe_isins', lambda: None)
    t = store._parquet('public_holders')
    assert list(t['symbol']) == ['ITC', '542910'] and 'xbrl_url' not in t and 'exchange' not in t
    (cur / 'bse_public_holders.parquet').unlink()
    assert list(store._parquet('public_holders')['symbol']) == ['ITC']   # NSE's alone until BSE's is written
