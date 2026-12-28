"""The site holds one copy of a table and reads it again only when its file changed (28 Dec 2026: over its host's memory limit)."""
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / 'streamlit_app'), str(ROOT)]


@pytest.fixture
def store(tmp_path, monkeypatch):
    import streamlit as st
    from data import store
    monkeypatch.setenv('INSIDERS_LOCAL_DATA', str(tmp_path))
    (tmp_path / 'clean/current').mkdir(parents=True)
    st.cache_data.clear(), st.cache_resource.clear()
    yield store
    st.cache_data.clear(), st.cache_resource.clear()


def put(root, name, rows, tag):
    import os
    f = root / f'clean/current/{name}.parquet'
    pd.DataFrame(rows).to_parquet(f)
    os.utime(f, ns=(tag, tag))


def test_a_table_is_read_again_only_when_its_file_changed(store, tmp_path):
    put(tmp_path, 'universe', {'isin': ['A', 'B'], 'in_universe': [True, False]}, 10**9)
    put(tmp_path, 'deals', {'isin': ['A', 'B'], 'v': [1, 2]}, 10**9)
    first = store.table('deals')
    assert list(first['isin']) == ['A']
    store._tags.clear()
    assert store.table('deals') is first            # same file: the same object, not a second copy
    put(tmp_path, 'universe', {'isin': ['A', 'B'], 'in_universe': [True, True]}, 2 * 10**9)
    store._tags.clear()
    assert list(store.table('deals')['isin']) == ['A', 'B']   # the list of companies it is cut to changed
    assert sorted(store._held()) == ['deals', 'universe isins']   # one copy of each


def test_a_read_that_gave_nothing_is_tried_again(store, tmp_path, monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(store.time, 'monotonic', lambda: now[0])
    made = iter([None, 'read'])
    assert store._keep('x', ('k',), lambda: next(made)) is None
    assert store._keep('x', ('k',), lambda: next(made)) is None    # not at once
    now[0] += 601
    monkeypatch.setattr(store, 'version', lambda keys: store._held()['x'][0])
    assert store._keep('x', ('k',), lambda: next(made)) == 'read'


def test_bytes_fetched_ahead_of_a_change_are_dropped(store, monkeypatch):
    class Client:
        def get_paginator(self, _):
            return self

        def paginate(self, Prefix, **_):
            return [{'Contents': [{'Key': 'artifacts/a', 'ETag': '2'}]}] if Prefix == 'artifacts/' else [{}]
    monkeypatch.delenv('INSIDERS_LOCAL_DATA')
    monkeypatch.setattr(store.r2_data, 'r2_configured', lambda: True)
    monkeypatch.setattr(store.r2_data, 'get_client', Client)
    monkeypatch.setattr(store.r2_data, '_bucket', lambda: 'b')
    monkeypatch.setattr(store, '_TAGS', {'artifacts/a': '1'})
    monkeypatch.setattr(store, '_FETCHED', {'artifacts/a': [b'old', 1, 0]})
    assert store._tags() == {'artifacts/a': '2'}
    assert store._FETCHED == {}
