"""Public shareholders over 1%: who they are, in each company and quarter, and what changed since the company's
previous quarter (docs/DATA_DICTIONARY.md, public_holders).

The shareholding pattern names every public shareholder holding more than 1% (Tables III and IV;
collectors/nse_events, parsers.parse_shp_public_holders). The rows are kept as filed; `holder_key` is the one
spelling used to follow a holder across companies and quarters. It only removes spelling and corporate-suffix
variants ("SBI Mutual Funds", "SBI MUTUAL FUND", "Sbi Mutual Fund." are one key); words that name a different
account stay ("Nippon Life India Trustee Ltd-A/C Nippon India Etf Nifty 50 Bees" is not "Nippon Life India
Trustee"). Nothing is matched by similarity.

Pure functions, no I/O.
"""
from __future__ import annotations

import html
import re
from difflib import SequenceMatcher

import pandas as pd

from .entities import entity_display

HOLDER_COLUMNS = ['event_id', 'record_id', 'symbol', 'isin', 'company', 'quarter_end', 'submission_date',
                  'holder_no', 'holder_name_filed', 'holder_name', 'holder_key', 'type', 'category', 'section',
                  'sub_category', 'shares', 'pct_of_company', 'holders_check', 'xbrl_url', 'xbrl_sha256', 'parsed_on']
# The investor types, in words (the `{type}` names of docs/DATA_DICTIONARY.md, shareholding)
TYPE_LABELS = {'mf': 'Mutual fund', 'insurance': 'Insurer', 'banks_fi': 'Bank or financial institution',
               'aif': 'AIF', 'other_dii': 'Pension fund or other domestic institution', 'fpi': 'Foreign portfolio investor',
               'other_foreign': 'Foreign direct or other foreign institution', 'govt': 'Government',
               'hni': 'Individual over ₹2 lakh', 'corporate': 'Body corporate', 'other_public': 'Other public'}
CHANGE_COLUMNS = ['isin', 'symbol', 'holder_key', 'holder_name', 'type', 'quarter_end', 'prev_quarter_end',
                  'shares', 'prev_shares', 'pct_of_company', 'prev_pct', 'change', 'shares_change', 'pct_change', 'prev_shares_now']

_SUFFIX = {'ltd', 'limited', 'pvt', 'private'}
_WORDS = {'co': 'company', 'corp': 'corporation', 'funds': 'fund', 'intl': 'international', 'schemes': 'scheme'}


def holder_key(name) -> str | None:
    """Lower case, punctuation out, `&` as `and`, Ltd / Limited / Pvt / Private and a leading "The" dropped, a few
    abbreviations and plurals spelled one way (Co, Corp, Intl, Funds, Schemes); "A/c", "A/C." written `ac` and kept with what
    follows it, so each account stays its own holder. Words joined by '-', as entity_key, so a key is also an
    /entity id."""
    if name is None or (isinstance(name, float) and pd.isna(name)):
        return None
    s = html.unescape(str(name)).lower().replace('&', ' and ')
    s = re.sub(r'\ba\s*/\s*c\b\.?', ' ac ', s)
    words = [_WORDS.get(w, w) for w in re.sub(r'[^a-z0-9]+', ' ', s).split()]
    words = [w for w in words if w not in _SUFFIX]
    if words[:1] == ['the']:
        words = words[1:]
    return '-'.join(words) or None


def holder_rows(holders: list[dict], filing: dict, check: str, sha: str | None, run_date: str) -> pd.DataFrame:
    """Parsed holders of one filing -> rows with the filing's identity (as promoter_group.member_rows)."""
    from .promoter_group import _identity
    rows = [{**_identity(filing), **h, 'holder_name': entity_display(h['holder_name_filed']),
             'holder_key': holder_key(h['holder_name_filed']), 'holders_check': check,
             'xbrl_sha256': sha, 'parsed_on': run_date} for h in holders]
    return pd.DataFrame(rows, columns=HOLDER_COLUMNS)


def clean_holders(batches: list[pd.DataFrame]) -> tuple[pd.DataFrame, dict]:
    """Write-once parse batches -> one holder list per company and quarter. A filing parsed twice keeps its latest
    parse; a revised filing for the same quarter replaces the original (latest submission)."""
    frames = [b for b in batches if b is not None and not b.empty]
    if not frames:
        return pd.DataFrame(columns=HOLDER_COLUMNS), {'filings': 0, 'holders': 0, 'companies': 0}
    df = pd.concat(frames, ignore_index=True)
    df['quarter_end'] = pd.to_datetime(df['quarter_end'], errors='coerce')
    df['submission_date'] = pd.to_datetime(df['submission_date'], errors='coerce')
    df = df[df['parsed_on'] == df.groupby('event_id')['parsed_on'].transform('max')]
    pick = (df.drop_duplicates('event_id').sort_values(['symbol', 'quarter_end', 'submission_date', 'event_id'])
              .drop_duplicates(['symbol', 'quarter_end'], keep='last')['event_id'])
    df = df[df['event_id'].isin(set(pick))].drop_duplicates(['event_id', 'holder_no'], keep='last')
    df = df.sort_values(['symbol', 'quarter_end', 'holder_no']).reset_index(drop=True)
    for c in ('shares', 'pct_of_company'):
        df[c] = pd.to_numeric(df[c], errors='coerce')
    df['holder_key'] = df['holder_name_filed'].map(holder_key)   # the stored parse may hold an older spelling rule
    filings = df.drop_duplicates('event_id')
    rep = {'filings': int(len(filings)), 'holders': int(len(df)), 'companies': int(df['symbol'].nunique()),
           'holder_keys': int(df['holder_key'].nunique()),
           'by_type': {str(k): int(v) for k, v in df['type'].value_counts().items()},
           'holders_check': {str(k): int(v) for k, v in filings['holders_check'].value_counts().items()},
           'quarters': {k.strftime('%Y-%m-%d'): int(v) for k, v in
                        filings['quarter_end'].value_counts().sort_index(ascending=False).head(4).items()}}
    return df[HOLDER_COLUMNS], rep


_FILLER = {'ac', 'a', 'c', 'and', 'of', 'the', 'fund', 'funds', 'trustee', 'trusteeship', 'company', 'under', 'different', 'various', 'sub',
           'account', 'accounts', 'scheme', 'through', 'its', 'lvf', 'mutual', 'inc', 'llc', 'llp', 'lp', 'plc', 'sa', 'pte'}


def _same_words(a: str, b: str) -> bool:
    """Two holder keys that differ only by filler words, a slip of spelling or a name cut short by the form."""
    x, y = a.split('-'), b.split('-')
    if len(min(a, b, key=len)) >= 24 and (a.startswith(b) or b.startswith(a)) and (len(a) in range(40, 60) or len(b) in range(40, 60)) \
            and not re.search(r'-[ivx]+$', max(a, b, key=len)):   # Tier I is not Tier II cut short
        return True                                    # the exchange form's own limit is about 50 letters
    only_x, only_y = [w for w in x if w not in y and w not in _FILLER], [w for w in y if w not in x and w not in _FILLER]
    if len(set(x) & set(y) - _FILLER) < 1 or len(only_x) != len(only_y):
        return False
    slip = lambda p, q: min(len(p), len(q)) >= 5 and SequenceMatcher(None, p, q).ratio() >= .8  # noqa: E731
    left = list(only_y)
    for w in only_x:
        hit = next((q for q in left if slip(w, q)), None)
        if hit is None:
            return False
        left.remove(hit)
    return True


_HOUSE = {'magnum': 'sbi', 'isif': 'icici', 'life': 'lic', 'lici': 'lic', 'icic': 'icici', 'templeton': 'franklin'}
_NOT_HOUSE = {'mutual', 'trustee', 'the'}
_LIC = re.compile(r'^(?:lici?-|l?ife-insurance-corporation)')


def _one_house(a: str, b: str, kind_a, kind_b, times: float) -> bool:
    """A mutual fund house files its whole holding under whichever scheme it likes, and LIC under one policy or another: Bharti Airtel, HUL and
    others showed LIC, SBI and ICICI as "new above 1%" (28 Dec 2026). Same house, both of one type, and the shares close."""
    if kind_a != kind_b:
        return False
    if kind_a == 'insurance':
        return bool(_LIC.match(a) and _LIC.match(b)) and .5 <= times <= 2
    first = lambda k: _HOUSE.get(k.split('-')[0], k.split('-')[0])  # noqa: E731
    # the NPS Trust is one holder too, named by whichever manager's scheme comes first (L&T, 3.6%, "new above 1%")
    return (kind_a == 'mf' or first(a) == 'nps') and first(a) == first(b) and first(a) not in _NOT_HOUSE and .8 <= times <= 1.25


def respelled(gone: pd.DataFrame, joined: pd.DataFrame) -> dict:
    """(isin, the key before) -> the key now, for a holder on both of a company's lists under two spellings: 3M India showed one
    trustee as "left" and "new" side by side, and 1,168 of 4,468 joined-or-left holders were such a pair or close to it
    (28 Dec 2026). A pair is one holder when the shares are within half a percent and at least half the words agree, or when the names
    differ only by filler, a slip or a cut end (`_same_words`) and the shares are within half to double. One to one, the
    nearest shares first. One fund house (or LIC) named by another scheme with close shares is one too (`_one_house`)."""
    kinds = lambda g: g['type'] if 'type' in g else [None] * len(g)  # noqa: E731
    now, out = {i: g for i, g in joined.groupby('isin')}, {}
    for i, g in gone.groupby('isin'):
        if i not in now:
            continue
        pairs = []
        for a, s, ka in zip(g['holder_key'], g['shares'], kinds(g)):
            for b, t, kb in zip(now[i]['holder_key'], now[i]['shares'], kinds(now[i])):
                if not (s and t and s > 0 and t > 0):
                    continue
                x, y, times = set(a.split('-')), set(b.split('-')), t / s
                if (abs(times - 1) <= .005 and len(x & y) / len(x | y) >= .5) or (.5 <= times <= 2 and _same_words(a, b)) or _one_house(a, b, ka, kb, times):
                    pairs.append((abs(times - 1), a, b))
        used_a, used_b = set(), set()
        for _, a, b in sorted(pairs):
            if a not in used_a and b not in used_b:
                out[(i, a)] = b
                used_a.add(a)
                used_b.add(b)
    return out


def _share_basis(now: pd.DataFrame, before: pd.DataFrame, last: pd.Series, prev: pd.Series, prices) -> pd.DataFrame:
    """Per company, how many of the latest filing's shares one share of the filing before became (`times`: 2 after a 1:1 bonus, 1 where
    nothing split), `sure`, and `read_off` where the figure is the holders' own rise. Two judges (28 Dec 2026: Tech Mahindra's holders all "added" half their shares, which was its bonus):
    the splits and bonuses in the price summary (slim.split_since), and the holders' own lines, whose shares over their % give the
    company's whole share count at each quarter end (`whole`: its rise). A rise neither explains is a fresh issue when the holders' shares
    stand still, and a split we hold no record of when they all rose with it; `sure` is False when they did neither."""
    from .slim import split_since
    isins = last.index.intersection(prev.index)
    q = pd.DataFrame({'isin': isins, 'a': last.reindex(isins).to_numpy(), 'b': prev.reindex(isins).to_numpy()})
    step = (split_since(q, prices, 'a', of='shares') / split_since(q, prices, 'b', of='shares')) if prices is not None else pd.Series(1.0, index=q.index)
    whole = lambda d: (d['shares'] / d['pct_of_company'] * 100).where(d['pct_of_company'].gt(0) & d['shares'].gt(0)).groupby(d['isin']).median()  # noqa: E731
    rise = q['isin'].map(whole(now) / whole(before))
    both = now[['isin', 'holder_key', 'shares']].merge(before[['isin', 'holder_key', 'shares']], on=['isin', 'holder_key'], suffixes=('', '_b'))
    both = both[both['shares'].gt(0) & both['shares_b'].gt(0)]
    held = (both['shares'] / both['shares_b']).groupby(both['isin'])
    ratio, n = q['isin'].map(held.median()), q['isin'].map(held.size()).fillna(0)
    out = []
    for k, w, m, c in zip(step, rise, ratio, n):
        close = lambda a, b, t: a == a and b == b and b > 0 and abs(a / b - 1) <= t  # noqa: E731
        if w != w:
            out.append((k if k == k else 1.0, k == k, False))
        elif close(w, 1, .1) or close(w, k, .04):
            out.append((1.0 if close(w, 1, .1) else k, True, False))
        elif close(m, w, .02) and c >= 2:
            out.append((w, True, True))
        else:       # a fresh issue, with a split or without: the nearer of the two, and proven by holders who did not move
            t = k if close(w, k, abs(w - 1)) else 1.0
            out.append((t, close(w, t, .15) or close(m, t, .02), False))
    q['times'], q['sure'], q['read_off'] = (list(v) for v in zip(*out)) if out else ([], [], [])
    return q.set_index('isin')[['times', 'sure', 'read_off']]


def changes(holders: pd.DataFrame, prices: pd.DataFrame | None = None) -> pd.DataFrame:
    """Each company's latest quarter against its previous one, per holder_key: `new` (named now, not in the previous
    list: crossed 1%), `exited` (named before, not now: under 1% or sold out; the filing does not say which),
    `added`, `cut`, `same`, each after splits and bonuses (`_share_basis`, from the price summary `prices` and the holders' own %);
    always by shares, never by the %: a holder who did nothing while the company issued shares is `same`, his % lower (Max Estates,
    31,282,950 shares, 19.12% to 18.33%); `diluted` says that in words.
    `unknown` when the company's share count changed for a reason we cannot tell and the shares and the % point opposite ways;
    `no_previous` when the company has only one quarter here (nothing to compare, not new).
    shares_change in shares of the latest quarter (`prev_shares` as filed, `prev_shares_now` on the latest quarter's basis), pct_change in points of the company (an exited holder's now is blank, the change is
    then minus the previous holding). One holder_key named twice in a list (two schemes filed under one name) is
    summed."""
    if holders is None or holders.empty:
        return pd.DataFrame(columns=CHANGE_COLUMNS)
    h = holders.dropna(subset=['isin', 'holder_key', 'quarter_end']).copy()
    h['quarter_end'] = pd.to_datetime(h['quarter_end'], errors='coerce')
    # "SBI Focused Equity Fund Various Scheme" and "... Various Schemes" in Hatsun read as one gone and one new (27 Dec 2026)
    h['holder_key'] = h['holder_key'].astype(str).str.replace(r'\bschemes\b', 'scheme', regex=True)
    qs = h.drop_duplicates(['isin', 'quarter_end'])[['isin', 'quarter_end']].sort_values(['isin', 'quarter_end'])
    qs['rank'] = qs.groupby('isin').cumcount(ascending=False)
    last = qs[qs['rank'] == 0].set_index('isin')['quarter_end']
    prev = qs[qs['rank'] == 1].set_index('isin')['quarter_end']
    agg = (h.groupby(['isin', 'quarter_end', 'holder_key'], as_index=False)
             .agg(symbol=('symbol', 'first'), holder_name=('holder_name', 'first'), type=('type', 'first'),
                  shares=('shares', 'sum'), pct_of_company=('pct_of_company', 'sum')))
    now = agg[agg['quarter_end'].eq(agg['isin'].map(last))]
    before = agg[agg['quarter_end'].eq(agg['isin'].map(prev))]
    key = lambda d: pd.MultiIndex.from_frame(d[['isin', 'holder_key']])  # noqa: E731
    same = respelled(before[~key(before).isin(key(now))], now[~key(now).isin(key(before))])
    if same:
        before = before.assign(holder_key=[same.get(k, k[1]) for k in zip(before['isin'], before['holder_key'])])
    out = now.merge(before[['isin', 'holder_key', 'holder_name', 'type', 'symbol', 'shares', 'pct_of_company']]
                    .rename(columns={'shares': 'prev_shares', 'pct_of_company': 'prev_pct', 'holder_name': 'prev_name',
                                     'type': 'prev_type', 'symbol': 'prev_symbol'}),
                    on=['isin', 'holder_key'], how='outer')
    out['quarter_end'] = out['isin'].map(last)
    out['prev_quarter_end'] = out['isin'].map(prev)
    for c, p in (('holder_name', 'prev_name'), ('type', 'prev_type'), ('symbol', 'prev_symbol')):
        out[c] = out[c].where(out[c].notna(), out[p])
    has_now, has_prev = out['shares'].notna(), out['prev_shares'].notna()
    basis = _share_basis(now, before, last, prev, prices)
    times = out['isin'].map(basis['times']).astype(float).fillna(1.0)
    out['prev_shares_now'] = out['prev_shares'] * times
    s, ps = out['shares'].fillna(0.0), out['prev_shares_now'].fillna(0.0)
    points = out['pct_of_company'].fillna(0.0) - out['prev_pct'].fillna(0.0)
    # a bonus share count is rounded, and one read off the percentages is rounder still
    alike = has_now & has_prev & times.ne(1) & (((s - ps).abs() <= ps * .0005) | (((s - ps).abs() <= ps * .02) & points.abs().lt(.05) & out['isin'].map(basis['read_off']).eq(True)))
    ps = ps.where(~alike, s)
    out['change'] = 'same'
    out.loc[has_now & has_prev & (s > ps), 'change'] = 'added'
    out.loc[has_now & has_prev & (s < ps), 'change'] = 'cut'
    lost = has_now & has_prev & out['isin'].map(basis['sure']).eq(False) & (((s > ps) & (points < -.05)) | ((s < ps) & (points > .05)))
    out.loc[lost, 'change'] = 'unknown'
    out.loc[has_now & ~has_prev, 'change'] = 'new'
    out.loc[~has_now & has_prev, 'change'] = 'exited'
    out.loc[out['prev_quarter_end'].isna(), 'change'] = 'no_previous'
    out['shares_change'] = (s - ps).round().where(out['prev_quarter_end'].notna() & ~lost)
    out['pct_change'] = (out['pct_of_company'].fillna(0.0) - out['prev_pct'].fillna(0.0)).round(4) \
        .where(out['prev_quarter_end'].notna())
    # largest holding first, the holders that left the list after them
    out = out.assign(_o=out['change'].eq('exited'), _p=out['pct_of_company'].fillna(out['prev_pct']))
    return out.sort_values(['isin', '_o', '_p'], ascending=[True, True, False])[CHANGE_COLUMNS].reset_index(drop=True)


def diluted(r: dict) -> str:
    """'Same shares, 19.1% before: new shares were issued' for a `same` holder whose % moved by a tenth of a point or more; '' otherwise."""
    pts, was = r.get('pct_change'), r.get('prev_pct')
    if r.get('change') != 'same' or pts is None or pts != pts or was is None or was != was or abs(pts) < .1:
        return ''
    return f'Same shares, diluted from {was:.2f}%' if pts < 0 else f'Same shares, {was:.2f}% before: the company has fewer shares'


def holdings_of(holders: pd.DataFrame, keys, prices: pd.DataFrame | None = None) -> pd.DataFrame:
    """Every company where one of `keys` is named at the company's latest quarter here, with the change since the
    company's previous quarter (`changes`), largest share of the company first."""
    keys = {k for k in keys if k}
    if holders is None or holders.empty or not keys:
        return pd.DataFrame(columns=CHANGE_COLUMNS)
    isins = set(holders.loc[holders['holder_key'].isin(keys), 'isin'].dropna())
    ch = changes(holders[holders['isin'].isin(isins)], prices)
    ch = ch[ch['holder_key'].isin(keys) & ch['change'].ne('exited')]
    return ch.sort_values('pct_of_company', ascending=False).reset_index(drop=True)
