"""BSE's insider trades of 2009 to 2015 (scripts/bse_old_tables.py) as rows the signals can read (docs/EARLY_TEST.md). Pure functions, no I/O.

What the old table does not say is worked out here: the role, from the clause the person filed under; the value, from the day's close; the day it was
public, from what was seen on the PDFs. A row that cannot be worked out is left out and counted."""
from __future__ import annotations

import re
import zlib

import numpy as np
import pandas as pd

from .symbols import line_of

PUBLIC_AFTER = pd.Timedelta(days=7)      # BSE's date is the day it was told; 99% of 192 filings checked by PDF were on its site within 7 days of it
MAX_LAG = pd.Timedelta(days=180)
TITLES = {'MR', 'MRS', 'MS', 'MISS', 'SMT', 'SHRI', 'SRI', 'DR', 'M', 'S', 'LTD', 'LIMITED', 'PVT', 'PRIVATE', 'HUF', 'THE'}
PROMOTER = re.compile(r'^\s*(y|promot|belongs to prom)', re.I)      # "Whether of the promoter group" in the SAST table, typed freely
OWNER_PCT = 5.0


def person(name) -> str:
    """A name without titles, in any order of its words."""
    return ' '.join(sorted(w for w in re.findall('[A-Z0-9]+', str(name).upper()) if w not in TITLES))


def number(s: pd.Series) -> pd.Series:
    return pd.to_numeric(s.astype('string').str.replace(',', '').str.strip(), errors='coerce').astype(float)


def last_day(s: pd.Series) -> pd.Series:
    """'23/12/2011 - 26/12/2011' -> the 26th."""
    return pd.to_datetime(s.astype('string').str.strip().str[-10:], format='%d/%m/%Y', errors='coerce')


def is_market(mode: pd.Series) -> pd.Series:
    """The filing says market, and not off market, inter-se or pledge."""
    m = mode.astype('string').fillna('').str.lower()
    return m.str.contains('market') & ~m.str.contains(r'off|inter|pledge|esop|allot|gift')


def rows_1992(d: pd.DataFrame) -> pd.DataFrame:
    side = d['Buy_Sell'].astype('string').str.strip().map({'B': 'BUY', 'S': 'SELL'})
    q, after = number(d['Quantity']), number(d['Quantity_after'])
    clause = d['Flag'].astype('string').str.strip().fillna('')
    return pd.DataFrame({'code': number(d['scrip_code']), 'name': d['Insider_name'], 'side': side, 'quantity': q, 'holding_after': after, 'pct_after': number(d['Perc_After']),
                         'market': is_market(d['FLD_MODE']), 'traded': last_day(d['transaction_date']), 'told': pd.to_datetime(d['BroadcastDTtm'], errors='coerce').dt.normalize(),
                         'role': clause.map({'13(4A)': 'promoter', '13(4)': 'director'}), 'law': 1992})


def rows_2015(d: pd.DataFrame) -> pd.DataFrame:
    c = {k: next(x for x in d if re.search(p, x)) for k, p in {
        'code': r'^Security Code', 'name': r'^Name of Person', 'cat': r'^Category', 'q': r'^Number of Securities Acq', 'before': r'^Number of Securities held Prior',
        'after': r'^Number of Securities held Post', 'pct': r'^Post-Transaction', 'side': r'^Transaction Type', 'to': r'To date', 'mode': r'^Mode', 'told': r'^Reported',
        'type': r'^Type of Securities Acq'}.items()}
    d = d[d[c['type']].astype('string').str.contains('equity', case=False).fillna(False)]
    cat = d[c['cat']].astype('string').fillna('').str.lower()
    role = pd.Series(np.select([cat.str.contains('promoter'), cat.str.contains('director'), cat.str.contains('kmp|key man')], ['promoter', 'director', 'kmp'], 'other'), index=d.index)
    side = d[c['side']].astype('string').str.strip().str.lower().map({'acquisition': 'BUY', 'buy': 'BUY', 'disposal': 'SELL', 'sale': 'SELL', 'sell': 'SELL'})
    q = number(d[c['q']])
    after = number(d[c['after']]).fillna(number(d[c['before']]) + q * side.map({'BUY': 1, 'SELL': -1}))
    day = lambda k: pd.to_datetime(d[c[k]].astype('string').str.strip(), format='%d %b %Y', errors='coerce')  # noqa: E731
    return pd.DataFrame({'code': number(d[c['code']]), 'name': d[c['name']], 'side': side, 'quantity': q, 'holding_after': after, 'pct_after': number(d[c['pct']]),
                         'market': is_market(d[c['mode']]), 'traded': day('to'), 'told': day('told'), 'role': role, 'law': 2015})


def once(t: pd.DataFrame) -> pd.DataFrame:
    """Each trade once, on the day it was first told, with the best role any copy of it gives. A copy is the same company, side, quantity and trade day by the
    same person, or with the same holding after it however the name is spelled."""
    t = t.assign(_r=t['role'].map({'promoter': 0, 'director': 1, 'kmp': 1}).fillna(2)).sort_values(['told', '_r'], kind='stable')
    for k in (['code', 'who', 'side', 'quantity', 'traded'], ['code', 'side', 'quantity', 'traded', 'holding_after']):
        whole = t[k].notna().all(axis=1)
        best = t[whole].sort_values('_r', kind='stable').drop_duplicates(k).set_index(k)['role']
        a = t[whole].drop_duplicates(k)
        a = a.assign(role=best.reindex(pd.MultiIndex.from_frame(a[k])).to_numpy())
        t = pd.concat([a, t[~whole]]).sort_values(['told', '_r'], kind='stable')
    return t.drop(columns='_r').reset_index(drop=True)


def with_roles(t: pd.DataFrame, sast: pd.DataFrame | None) -> pd.DataFrame:
    """A person whose own filings, or the SAST table, once say promoter or director keeps that role in the company; the company's own notices (13(6)) say none.
    What is left is `other`."""
    key = t['code'].astype('Int64').astype('string') + '|' + t['who']
    said = t.assign(k=key).dropna(subset=['role'])
    prom, off = set(said.loc[said['role'].eq('promoter'), 'k']), set(said.loc[said['role'].isin(['director', 'kmp']), 'k'])
    if sast is not None and len(sast):
        y = sast[sast['Fld_NameOfPG'].astype('string').fillna('').str.match(PROMOTER)]
        prom |= set(y['scrip_code'].astype('string').str.strip() + '|' + y['shareholdername'].map(person))
    role = np.select([key.isin(prom) | t['role'].eq('promoter'), key.isin(off) | t['role'].isin(['director', 'kmp'])], ['promoter', 'director'], 'other')
    return t.assign(role=role)


def table(i92: pd.DataFrame, i15: pd.DataFrame, sast: pd.DataFrame, line_by_code: dict) -> tuple[pd.DataFrame, dict]:
    """(trades with a company, counts by reason)."""
    t = pd.concat([rows_1992(i92), rows_2015(i15)], ignore_index=True)
    n = {'rows': len(t)}
    t['who'] = t['name'].map(person)
    bad = {'no side or quantity': t['side'].isna() | ~t['quantity'].gt(0), 'no trade day or day told': t['traded'].isna() | t['told'].isna(),
           'traded after it was told': t['traded'] > t['told'], 'told over 180 days late': t['told'] - t['traded'] > MAX_LAG}
    gone = pd.Series(False, index=t.index)
    for why, m in bad.items():
        n[why] = int((m & ~gone).sum())
        gone |= m
    t = once(t[~gone])
    n['the same trade again'] = n['rows'] - sum(n[k] for k in bad) - len(t)
    t = with_roles(t, sast)
    t['isin'] = t['code'].map(line_by_code)
    n['trades'], n['company not found among NSE prices'] = len(t), int(t['isin'].isna().sum())
    return t.dropna(subset=['isin']).reset_index(drop=True), n


def for_signals(t: pd.DataFrame, raw_price: pd.Series, cap: pd.Series, wait: pd.Timedelta = PUBLIC_AFTER, big_holders: bool = False) -> pd.DataFrame:
    """The columns signals.py and track.py read. `big_holders`: one of no known role holding 5% or more is read as an owner."""
    role = t['role'].where(~(big_holders & t['role'].eq('other') & t['pct_after'].ge(OWNER_PCT)), 'promoter')
    value = t['quantity'] * raw_price
    sign = t['side'].map({'BUY': 1.0, 'SELL': -1.0})
    # more shares than the company has, or a price we do not hold: not to be counted
    unsure = value.isna() | (value > cap)
    return pd.DataFrame({'isin': t['isin'], 'company': t['isin'], 'nse_symbol': t['isin'], 'person_id': t['who'], 'person_name': t['name'].astype(str), 'person_role': role,
                         'side': t['side'], 'quantity': t['quantity'], 'holding_before': (t['holding_after'] - sign * t['quantity']).clip(lower=0), 'value': value, 'signed_value': value * sign,
                         'pct_of_mcap': value / cap * 100, 'market_cap': cap, 'market_cap_at_trade': cap, 'is_market': t['market'], 'is_primary': True, 'needs_review': unsure,
                         'trade_date_to': t['traded'], 'broadcast_date': t['told'] + wait})


def fill_isins(px: pd.DataFrame, listed: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """NSE's files name no ISIN until 2011. A symbol takes the first ISIN it printed under later; one never seen again takes that of BSE's list under the
    same short name, if no other symbol trades under it; the rest stay a line of their own ('?' and a code), out of every pool but not hidden."""
    px = px.sort_values('date', kind='stable')
    blank = px['isin'].astype('string').fillna('').str.len().lt(12)
    known = px[~blank].drop_duplicates('symbol').set_index('symbol')['isin']
    used = set(line_of(px.loc[~blank, 'isin']))
    b = listed[listed['isin'].astype('string').str.match(r'^INE\w{9}$').fillna(False)].drop_duplicates('symbol', keep=False).set_index('symbol')['isin']
    b = b[~line_of(b).isin(used)]
    sym = px.loc[blank, 'symbol']
    got = sym.map(known).fillna(sym.map(b))
    out = px.copy()
    out['isin'] = out['isin'].astype(object)
    out.loc[blank, 'isin'] = got.fillna(sym.map(lambda s: f'?{zlib.crc32(str(s).encode()):08X}01X')).to_numpy()
    u = pd.DataFrame({'s': sym, 'how': np.where(sym.isin(known.index), 'its own later ISIN', np.where(sym.isin(b.index), "BSE's list", 'none'))})
    return out, u.drop_duplicates()['how'].value_counts().to_dict()


SPLIT = re.compile(r'(?:spl|sub-?\s*div).*?(\d+(?:\.\d+)?)\s*(?:/-)?\s*(?:per\s+share\s*)?to\s*(?:face\s+value\s*)?(?:(?:of\s*)?r[se]\.?\s*)?(\d+(?:\.\d+)?)', re.I | re.S)
BONUS = re.compile(r'\bbon(?:us)?\b[^\d]{0,20}(\d+)\s*:\s*(\d+)', re.I)


def filed_actions(acts: pd.DataFrame) -> pd.DataFrame:
    """NSE's lines of 2010-2015 as splits and bonuses the adjuster reads: 'Fv Split Rs.10 To Rs.2', 'Bon 1:1/Fv Spl Rs.5tors.2', 'Face Value Split Rs 10 To Re 1'.
    A line that says one is replaced by a row for each; every other line stays as it is."""
    said = acts['subject'].astype('string').fillna('')
    s, b = said.str.extract(SPLIT).astype(float), said.str.extract(BONUS)
    s = s[(s[0] > s[1]) & s[1].gt(0)]
    split = acts.loc[s.index].assign(purpose='split', face_value_from=s[0], face_value_to=s[1], ratio=None, subject=None)
    b = b.dropna()
    bonus = acts.loc[b.index].assign(purpose='bonus', ratio=b[0] + ':' + b[1], subject=None)
    return pd.concat([acts.drop(index=s.index.union(b.index)), split, bonus], ignore_index=True)
