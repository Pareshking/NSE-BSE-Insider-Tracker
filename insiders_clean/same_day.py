"""Owners' and large holders' trades and pledges read from the document filed the same day. No I/O.

NSE's and BSE's own takeover lists (`sast`, `bse_sast`, `encumbrances`, `bse_encumbrances`) add a filing one to three weeks after the
company made it public, and a plain letter ("Acquisition of Shares by ..., Promoter") is on no list at all: HFCL's owner bought on seven
days of December 2026 and Edelweiss's on five while the pages showed nothing. The document itself is public within hours.

Three layouts are read, each only where its own arithmetic holds; anything else is `not_read` with the reason, never a guess:

* the Reg 29(1)/29(2) form: shares held before, moved, held after. Kept when before + moved = after (bought) or before - moved = after
  (sold), and not both (a transfer inside one form);
* a letter that says who bought or sold how many shares, "from A shares to B shares": kept when A and B differ by exactly that number;
* the Reg 31(1)/31(2) table: shares held, pledged before, each event, pledged after. Kept when pledged before, plus and minus the
  events, is pledged after.

The text is never kept: it holds tax numbers and home addresses. Rows have the columns of the exchanges' lists, and `without_listed`
drops a row once an exchange's own list (or the insider list) has the same trade.
"""
from __future__ import annotations

import hashlib
import re
from difflib import SequenceMatcher

import pandas as pd

VERSION = 14              # 12: scans are read by scan_readers.py, and kept when two readings agree; 13: "on the market" needs two as well; 14: a stock's code is no name, and a range of years with a long dash is seen
GOOD_SINCE = {'stake': 12, 'pledge': 12}          # a filing read whole by this version or later is not opened again: only what was not read is
TRIED_SINCE = 12                                 # a filing this version could not read is not opened again until this number is raised
# BSE filings (their time) read by a rule since corrected: opened once more
AGAIN = {'2026-12-26T14:23:32', '2026-12-28T10:45:11'}
WINDOW_DAYS = 14          # the exchanges' lists catch up in one to three weeks
LATE_DAYS = 10            # the law gives two working days: a trade dated earlier than this is looked at twice
MAX_AGE_DAYS = 150        # a trade dated longer than this before its filing is a misread date
MIN_SHARES = 100

TAKEOVER = r'takeover|\bsast\b'
REG29 = r'29\s*\(\s*[12]\s*\)|\breg(?:ulation)?s?\.?\s*29\b'
REG31 = r'31\s*\(\s*[12]\s*\)|\breg(?:ulation)?s?\.?\s*31\b'
LETTER = r'(?:acquisition|purchase|disposal|sale) of (?:equity )?shares (?:by|of|from)\b.*\b(?:promoter|mr|mrs|ms|shri|smt|dr)\b|(?:pledg\w*|encumbrance) of (?:equity )?shares|(?:creation|release|invocation) of (?:pledge|encumbrance)'
# another document, or one with no trade of its own
OTHER = (r'trading window|31\s*A\b|re-?classif|31\s*\(\s*4\s*\)|open offer|public announcement|newspaper|code of conduct|7\s*\(\s*[123]\s*\)|insider trading\)?\s*reg'
         r'|\b10\s*\(\s*[1567]\s*\)|regulation 10\b|annual disclosure|30\s*\(\s*[12]\s*\)|employee stock|\besop\b|sale of land|board meeting')

STAKE_COLUMNS = ['event_id', 'symbol', 'isin', 'company', 'target_company', 'transaction_date', 'trade_date_from', 'trade_date_to', 'acquirer_name', 'acquirer_id', 'is_promoter', 'regulation',
                 'action_type', 'mode', 'is_market', 'shares_traded', 'percent_equity_traded', 'shares_acquired', 'shares_sold', 'shares_after', 'pct_acquired', 'pct_sold', 'post_stake_pct',
                 'broadcast_date', 'broadcast_ts', 'attachment', 'listed_on', 'source', 'held_back_reason', 'holder_kind', 'from_scan']
PLEDGE_COLUMNS = ['event_id', 'symbol', 'isin', 'company', 'promoter_name', 'promoter_id', 'event_type', 'encumbrance_type', 'lender', 'shares', 'pct_of_company', 'event_from', 'event_to',
                  'encumbered_shares', 'encumbered_pct', 'post_event_holding', 'post_event_holding_pct', 'reporting_date', 'broadcast_date', 'attachment', 'listed_on', 'source', 'from_scan']
READ_COLUMNS = ['event_id', 'symbol', 'isin', 'company', 'exchange', 'about', 'broadcast_at', 'file_url', 'version', 'status', 'reason', 'tries']


# ---- which filings ---------------------------------------------------------------------------------------------------------------

def about(said: str, subcategory: str = '') -> str | None:
    """'stake', 'pledge' or None, from the exchange's heading and the company's own line."""
    s, sub = str(said or ''), str(subcategory or '')
    if re.search(r'29\s*\(\s*[12]\s*\)', sub):
        return 'stake'
    if re.search(r'31\s*\(\s*1\s*\)', sub):
        return 'pledge'
    if sub and re.search(r'regulation 10|reg\.? ?10|31\s*\(\s*4|insider|trading window', sub, re.I):
        return None
    if re.search(OTHER, s, re.I):
        return None
    if re.search(TAKEOVER, s, re.I):
        return 'stake' if re.search(REG29, s, re.I) else 'pledge' if re.search(REG31, s, re.I) else 'stake' if re.search(r'disclosure under sebi takeover', s, re.I) else None
    m = re.search(LETTER, s, re.I)
    return None if not m else 'pledge' if re.search(r'pledg|encumb', m.group(0), re.I) else 'stake'


def wanted(ann: pd.DataFrame, today, days: int = WINDOW_DAYS) -> pd.DataFrame:
    """The filings to read, newest first. `ann`: event_id, symbol, isin, company, subject, text, file_url, broadcast_at, exchange, subcategory."""
    if ann.empty:
        return ann.assign(about=[])
    day = pd.to_datetime(ann['broadcast_at'].astype(str).str[:10], errors='coerce')
    a = ann[day.gt(pd.Timestamp(today) - pd.Timedelta(days=days)) & ann['file_url'].astype(str).str.startswith('http')]
    a = a.assign(about=[about(f'{s} {t}', c) for s, t, c in zip(a['subject'], a['text'], a['subcategory'])])
    a = a[a['about'].notna()].sort_values('broadcast_at', ascending=False, kind='stable')
    return a.drop_duplicates('event_id').reset_index(drop=True)


# ---- the words -------------------------------------------------------------------------------------------------------------------

MONTHS = {m: i for i, m in enumerate(('jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec'), 1)}
_MON = r'(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*'
DATES = (re.compile(r'(?<!\d)(\d{1,2})\s?[./-]\s?(\d{1,2})\s?[./-]\s?(20\d\s?\d)(?!\d)'),
         re.compile(rf'(?<!\d)(\d{{1,2}})(?:\s*(?:st|nd|rd|th)|[^\s\d]{{1,3}})?[\s,.-]*{_MON}[\s,.;-]*(20\d\s?\d)(?!\d)', re.I),
         re.compile(rf'{_MON}[\s.]*(\d{{1,2}})\s*(?:st|nd|rd|th)?\s*[,;.]?\s*(20\d\s?\d)(?!\d)', re.I))


def dates(text: str) -> list:
    """Every date in the text, in order of appearance."""
    return [d for _, d in _dated(text)]


def _dated(text: str) -> list:
    out = []
    for k, rule in enumerate(DATES):
        for m in rule.finditer(text):
            a, b, y = m.groups()
            y = re.sub(r'\s', '', y)
            d, mo = (int(a), int(b)) if k == 0 else (int(a), MONTHS[b.lower()]) if k == 1 else (int(b), MONTHS[a.lower()])
            try:
                out.append((m.start(), pd.Timestamp(int(y), mo, d)))
            except ValueError:
                continue
    return sorted(out)


# Indian or western grouping, or six and more digits in one run; a scan's point for a comma (3.43.638) is read as a comma
COUNT = re.compile(r'(?<![\d.,])(\d{1,3}(?:[,.] ?\d{2,3})*[,.] ?\d{3}|\d{3,12})(?![\d%])(?!\s*%)(?![.,]\d)')


def counts(text: str) -> list:
    """(position, whole number) of each share count; a percentage (two decimals, or a % after it) is not one."""
    out = []
    for m in COUNT.finditer(text):
        raw = m.group(1).replace(' ', '')
        if re.fullmatch(r'\d{1,3}\.\d{3}', raw):   # 12.554 is a percentage or a thousand: not knowable
            continue
        n = int(re.sub(r'[.,]', '', raw))
        if n >= MIN_SHARES:
            out.append((m.start(), n))
    return out


PCT = re.compile(r'(?<![\d.,])(\d{1,2}[.,]\d{1,4}|100(?:\.0+)?)\s*%?(?![\d,])')


def _pct_after(text: str, pos: int, n: int) -> float | None:
    """The percentage beside this count (at `pos`): the first one within the same row."""
    m = COUNT.match(text, pos)
    rest = text[m.end() if m else pos:][:60]
    hit = re.match(r'[^\d]{0,40}?(\d{1,2}[.,]\d{1,6}|100(?:\.0+)?|0)\s*%?(?![\d,])', rest)
    return float(hit.group(1).replace(',', '.')) if hit else None


TITLE = r'(?:mr|mrs|ms|dr|shri|smt|m/s)\b\.?\s*'
NAME_END = r'\s*(?:\(|,|;|:|\bpromoter|\bbeing\b|\bforming\b|\bthe\b|\bunder\b|\bin (?:respect|relation|terms|compliance)|\bregarding\b|\bwith\b|\bfor\b|\bhas\b|\bhave\b|\bon\b|\bpursuant\b|\bdated\b|\bwho\b|\bwhich\b|\bmanaging\b|\bchairman\b|\ba (?:promoter|member)|\n\s*\n|$)'


def _clean_name(s: str | None, company: str = '') -> str | None:
    s = re.sub(r'\s+', ' ', str(s or '')).strip(' .,:;|-–_*')
    for _ in range(5):
        s = re.sub(r'^(?:\(?\d{1,2}\)?[.)]?|and|in|with|persons?|the|acquirers?|sellers?|buyers?|promoters?|/|[-–:.]+)[\s:–-]+', '', s, flags=re.I)
        s = re.sub(rf'^{TITLE}', '', s, flags=re.I).strip(' .,:;|-–_*')
    if not s[:1].isupper():
        return None
    if not 4 <= len(s) <= 70 or re.search(r'\d{3}|regulation|disclosure|exchange|sebi|name\(?s|target company|concert|@|not applicable|\bsymbol\b|\bscrip\b|\bisin\b|stock code|company code', s, re.I) or not re.search(r'[A-Za-z]{3}', s):
        return None
    bare = lambda x: re.sub(r'[^a-z]|limited|ltd', '', str(x).lower())  # noqa: E731
    if bare(s) == bare(company) or s.lower() in ('promoter', 'promoters', 'promoter group', 'members', 'the company', 'following', 'yes'):
        return None
    return s.title() if s.isupper() and ' ' in s else s


def who(text: str, company: str = '') -> str | None:
    """The person or firm the filing is about: from the form's own row, else from the covering letter."""
    t = re.sub(r'[ \t]+', ' ', text)
    tries = []
    m = re.search(r'name\(?s?\)?\s*of the target company(.{0,900}?)whether\s+the', t, re.I | re.S)
    if m:   # the rows between the company's name and "Whether the acquirer belongs to": what is left when the form's printed words go
        left = re.sub(r'\(TC\)|name\s*\(?s?\)?\s*of\s*the\s*(?:acquirers?|sellers?)\s*(?:/\s*sellers?)?|and\s*persons?\s*acting|persons?\s*acting|in\s*concert|\(PACs?\)|with\s*the\s*(?:acquirer|seller)(?:\s*/\s*seller)?|^\s*acquirer\s*$|\bacting\b|\bconcert\b', '\n', m.group(1), flags=re.I | re.M)
        rows = [r for r in re.split(r'\n| {3,}|\|', left)]
        tries += [re.sub(r'\((?:acquirer|seller|promoter)[^)]*\)?', '', r, flags=re.I) for r in rows if not re.search(r'\bPACs?\b', r)]
    for rule in (rf'(?:received|receipt of (?:a )?disclosures?)\s+(?:\w+\s+){{0,3}}?from\s+(.{{4,90}}?){NAME_END}', rf'inform you that\s+(.{{4,80}}?){NAME_END}', rf'by\s+({TITLE}.{{4,60}}?){NAME_END}'):
        k = re.search(rule, t, re.I | re.S)
        tries.append(k.group(1) if k else None)
    form = [n for n in (_clean_name(x, company) for x in tries[:-3]) if n]
    letter = [n for n in (_clean_name(x, company) for x in tries[-3:]) if n]
    # the letter names one person in a sentence; the form's row is cut by its columns. A fund's manager signs for the fund the form names.
    if letter and not (form and re.search(r'management|asset|trustee|company secretary', letter[0], re.I)):
        return letter[0]
    return (form or letter or [None])[0]


def promoter(text: str) -> bool | None:
    m = (re.search(r'(.{0,60})whether\s+the\s+(?:acquirers?|sellers?|person)?[^.]{0,40}?belongs?(.{0,260})', text, re.I | re.S)
         or re.search(r'(.{0,60})\bthe\s+(?:acquirers?|sellers?)\W{0,3}belongs?(.{0,260})', text, re.I | re.S))   # "Wheather", or a word the scan lost (Usha Martin, Lincoln)
    if m:
        box = m.group(1)[-12:] + ' ' + re.split(r'name\s*\(?s?\)?\s*of\s*the\s*stock', m.group(2), flags=re.I)[0]
        box = re.sub(r'promoters?\s*/\s*promoters?\s*group', ' ', box, flags=re.I)
        if re.search(r'yes', box, re.I) or re.search(r'(?:^|\n)\W*promoters?(?:\s+group)?\W*$', m.group(1), re.I):   # the answer printed on its own line above the question (TTL)
            return True
        if re.search(r'\bnot?\b', box, re.I):
            return False
        if re.search(r'promoter', re.sub(r'(?:to|/)\s*promoters?|promoters?\s*group', ' ', box, flags=re.I), re.I):
            return True
    if re.search(r'mutual fund', text, re.I):
        return False
    return True if re.search(r'\ba (?:member of the )?promoter(?: group)?|,\s*(?:one of the )?promoters?\b|\(promoters?\)|part of the promoter', text, re.I) else None


OFF = (('Gift', r'\bgift'), ('Inter-se Transfer', r'inter[ -]*-? *se\b'), ('Off Market', r'off[ -]*market'), ('Preferential Offer', r'preferential'), ('Rights Issue', r'rights? (?:issue|entitle)'),
       ('Conversion of Warrants', r'warrant'), ('ESOP', r'\besops?\b|stock option'), ('Scheme', r'scheme of|amalgamation|demerger|arrangement'), ('Invocation of Pledge', r'invo[ck]'), ('Pledge', r'\bpledge'),
       ('Transmission', r'transmission|inherit|\bwill\b'), ('Open Offer', r'open offer'), ('Offer for Sale', r'offer for sale|\bofs\b'), ('Buyback', r'buy ?-?back'))
MARKET = r'open[ -]*market|on[ -]*market|market (?:purchase|sale|buy|sell)|(?:bulk|block) deal|secondary market|(?:on|through) (?:the )?(?:floor of the )?stock exchange'
PRINTED = (r'open\s*market', r'off[ -]*market', r'public\s*issue', r'rights?\s*issue', r'preferential\s*(?:allotment|issue|offer)?', r'inter[ -]*-?\s*se\b')


def how(text: str) -> tuple[str | None, bool | None]:
    """(mode, on the market or not) from the form's "Mode of acquisition / sale" row, else from the letter's own sentence."""
    m = re.search(r'(.{0,90})mode\s+of\s+(?:acqui|sale|dispos)\w*(.{0,900}?)(?:date\s+of\s+(?:acqui|sale|dispos|receipt)|salient|equity\s+share\s+capital|$)', text, re.I | re.S)
    if m:
        before = m.group(1).split('\n')[-1]   # a column printed before its label ends on the label's own line
        box = re.sub(r'\s+', ' ', f'{before} {m.group(2)}')
        if re.search(r'\be\.? ?g\b|off[ -]*market ?/|/ ?off[ -]*market', box, re.I):   # the form prints each of these once itself: only a second one is the answer
            for p in PRINTED:
                box = re.sub(p, ' ', box, count=1, flags=re.I)
        for name, rule in OFF:
            if re.search(rule, box, re.I):
                return name, False
        if re.search(MARKET, box, re.I):
            return 'Open Market', True
    letter = re.split(r'name\(?s?\)?\s*of the target company|before\s+the\s+(?:acqui|sale|dispos)|mode\s+of\s+(?:acqui|sale|dispos)', text, flags=re.I)[0]   # never the form's own printed list
    for name, rule in OFF[:3]:
        if re.search(rule, letter, re.I):
            return name, False
    return ('Open Market', True) if re.search(MARKET, letter, re.I) else (None, None)


# ---- Reg 29 and the letters ---------------------------------------------------------------------------------------------------------

BEFORE = re.compile(r'before\s+the\s+(?:said\s+)?(?:acqui|aequi|sale|dispos|transact|purchase|above|[^:]{0,60}?(?:consideration|holding))', re.I)
MOVED = re.compile(r'details\s*of\s*(?:the\s*)?(?:acqui|aequi|sale|dispos|shares|transact|purchase)', re.I)
AFTER = re.compile(r'after\s+the\s+(?:said\s+)?(?:[^\n:]{0,24}?/?\s*(?:sale|disposal)\b|acqui|nequi|aequi|sale|dispos|transact|purchase|above|[^\n]{0,40}?holding)', re.I)
SIGNED = re.compile(r'\bdate\s*:', re.I)   # "Date: 30.12.2026" beside the signature, never the day of the trade; right after the label it is the answer itself
FORM_END = re.compile(r'mode\s+of\s+\W*acqui|mode\s+of\s+(?:sale|dispos)|date\s+of\s+(?:acqui|sale|dispos)|equity\s+share\s+capital', re.I)


ROW = re.compile(r'shares[\s_]+carrying[\s_]+voting(?!\s+rights?\s+in\s)', re.I)   # the first row of each of the form's three parts


NIL_ROW = re.compile(r'(?<![\w.,])(?:nil|0(?:\.0+)?|-{1,2}|–)(?![\w.,])|encumbrance', re.I)


def _rows(text: str, start: int, end: int) -> list:
    """Where the row "Shares carrying voting rights" stands, not the warrants' "entitles the acquirer to receive shares carrying voting rights"."""
    return [m.start() for m in ROW.finditer(text, start, end) if not re.search(r'(?:receive|equity)\s*$', text[max(0, m.start() - 14):m.start()], re.I)]


def _mended(text: str) -> str:
    """9,03,16,39 1 is 9,03,16,391 split by the page, and 6,038,4861 is 6,038,486 with a footnote mark; December 16,2026 is a date."""
    text = re.sub(r'(?<![\d.,])(\d{1,3}(?:,\d{2,3})*,)(?:(\d) (\d{2})|(\d{2}) (\d))(?![\d.,%/])', lambda m: m.group(1) + ''.join(x for x in m.groups()[1:] if x), text)
    return re.sub(r'(?<![\d.,])(\d{1,3}(?:,\d{2,3})+,\d{3})\d(?![\d.,%])', r'\1', text)


def _share(part: str, n: int) -> float | None:
    """The percentage printed beside this count, wherever the part has it."""
    return next((x for p, c in counts(part) if c == n and (x := _pct_after(part, p, n))), None)


def _agree(b: int, pb: float | None, a: int, pa: float | None) -> bool:
    """The two holdings and their percentages point to one share capital, to the rounding: the figures are read right."""
    return bool(pb and pa and a and b) and abs(b / pb * pa / a - 1) <= .006 * (1 / pb + 1 / pa)


def _fits(part_b: str, b: int, part_a: str, a: int) -> bool:
    return _agree(b, _share(part_b, b), a, _share(part_a, a))


def _lost_one(parts: tuple, own: list) -> tuple | None:
    """Where a scan lost the holding before or after: the other one and the number moved are each printed twice, and of adding and taking
    away only one agrees with the percentage printed for the lost holding."""
    n = _named_twice(parts[1], own[1])
    for lost, kept in ((0, 2), (2, 0)):
        k = _named_twice(parts[kept], own[kept])
        said = {x for p, c in counts(parts[lost]) if (x := _pct_after(parts[lost], p, c))}
        if n and k and len(said) == 1 and (pk := _share(parts[kept], k)):
            ps = said.pop()
            fit = [x for x in (k - n, k + n) if x > 0 and _agree(x, ps, k, pk)]
            if len(fit) == 1:
                b, a = (fit[0], k) if lost == 0 else (k, fit[0])
                return b, n, a, 1 if a > b else -1, None, False, ps if lost == 2 else pk
    return None


def _named_twice(part: str, own: list) -> int | None:
    """The one holding in the part, printed in its row and again in the total."""
    seen = [n for _, n in counts(part)]
    return own[0][1] if own and len({n for _, n in own}) == 1 and set(seen) == {own[0][1]} and len(seen) > 1 else None


def _few(part: str) -> list:
    """(position, count) of a holding below 100 shares, known by the nil percentage beside it: "10 0.00"."""
    return [(m.start(1), int(m.group(1))) for m in re.finditer(r'(?<![\d.,])([1-9]\d?)\s+0?\.0\d*(?!\d)', part)]


def _parts(text: str):
    """(before, moved, after, where the after part starts and ends, whether the form's own headings mark them) for each place the form may be."""
    for m in BEFORE.finditer(text):
        a0 = AFTER.search(text, m.end())
        rows = _rows(text, m.end(), min(a0.start() if a0 else len(text), m.end() + 6000))
        k = MOVED.search(text, m.end())
        if k and (not a0 or k.start() < a0.start()):
            cut = k.start(), k.end()
        elif len(rows) > 1 or rows and not counts(text[m.end():rows[0]]) == []:
            cut = rows[-1], rows[-1]
        elif len(rows) == 1 and NIL_ROW.search(text[m.end():rows[0]]):
            cut = rows[0], rows[0]
        else:
            cut = None
        f = AFTER.search(text, cut[1]) if cut else None
        if f and f.start() - m.start() <= 6000:
            yield (m.end(), *cut, f.start(), f.end(), True)
    if not AFTER.search(text) and len(rows := _rows(text, 0, len(text))) == 2 and rows[1] - rows[0] <= 3000:   # the last heading and its row are lost
        yield rows[0], rows[1], rows[1], min(rows[1] + 160, len(text)), min(rows[1] + 160, len(text)), False
    rows = _rows(text, 0, len(text))   # a scan lost the headings: the three rows alone, and the percentages must bear the figures out
    if len(rows) > 2 and rows[2] - rows[0] <= 6000:
        yield rows[0], rows[1], rows[1], rows[2], rows[2], False


def _triple(b: list, d: list, a: list) -> tuple | None:
    """(before, moved, after, sign, position of after) with the most shares moved, where the three add up. None where a number both
    adds and takes away, or nothing adds up."""
    nb, na = {n: p for p, n in reversed(b)}, {n: p for p, n in reversed(a)}
    up, down = [], []
    for _, n in d:
        up += [(n, x) for x in nb if x + n in na]
        down += [(n, x) for x in nb if x - n in na]
        if n in na and not any(x + n in na or x - n in na for x in nb):
            up += [(n, 0)] if not nb else []
        if n in nb and not na:
            down.append((n, n))
    if not up and not down or up and down and max(up)[0] == max(down)[0]:
        return None
    sign = 1 if not down or up and max(up)[0] > max(down)[0] else -1
    n = max(up if sign > 0 else down)[0]
    start = min(x for k, x in (up if sign > 0 else down) if k == n)   # the one who traded, not the group's total
    after = start + sign * n
    many = len({k for k, _ in up + down}) > 1
    return start, n, after, sign, na.get(after), many


def read_stake(text: str, filed_on, company: str = '') -> dict:
    """The one trade in a Reg 29 filing or a letter, or {'reason': why not}."""
    filed = pd.Timestamp(filed_on).normalize()
    text = _mended(text)
    got, reason, held = None, 'the form’s figures do not add up', False
    for b0, b1, d0, d1, a0, marked in _parts(text):
        e = FORM_END.search(text, a0)
        end = e.start() if e and e.start() - a0 < 3500 else a0 + 2500
        parts = text[b0:b1], text[d0:d1], text[a0:end]
        # the shares themselves first: warrants turned into shares leave one row and enter another. Last, where a scan lost the number moved
        # in its row: the difference between before and after, if the filing names that very number anywhere
        own = [counts(re.split(r'warrants?\s*/', x, flags=re.I)[0]) for x in parts]
        t = _triple(*own) or _triple(*(counts(x) for x in parts)) or (_triple(own[0], counts(text), own[2]) if not own[1] and len({n for _, n in own[0]}) == 1 == len({n for _, n in own[2]}) else None)
        if t is None and (few := _few(parts[0].split('Warrants')[0])):   # 10 shares held, then 1,48,650 bought
            t = _triple(few, own[1], own[2])
        if t is None and not own[1]:   # the number moved is unreadable, both holdings are printed twice and their percentages agree
            was, now = _named_twice(parts[0], own[0]), _named_twice(parts[2], own[2])
            if was and now and was != now and _fits(parts[0], was, parts[2], now):
                t = _triple(own[0], [(0, abs(now - was))], own[2])
        if t and t[2] == 0 and not NIL.search(parts[2][:400]) or t and t[0] == 0 and not NIL.search(parts[0][:250]) and not (_share(parts[1], t[1]) and _share(parts[1], t[1]) == _share(parts[2], t[2])):
            t = None   # "sold everything" and "held nothing before" need the nil to be printed: a scan may have lost the number
        if t and t[0] == 0 and (w := re.search(r'warrants?(.*?)\btotal\b(.{0,60})', parts[0], re.I | re.S)) and counts(w.group(2)) and not counts(w.group(1)):
            t = _triple(*(counts(x) for x in parts))   # the total says something was held: the shares' own row is unreadable (544687)
            t = t if t and t[0] else None
        if marked and not own[1] and NIL.search(parts[1][:200]) and own[0] and own[2] and max(own[0], key=lambda x: x[1])[1] == max(own[2], key=lambda x: x[1])[1]:
            return {'reason': 'no shares moved: only the share of the company changed'}   # new shares issued to others, say
        held = held or marked and bool({n for _, n in own[0]} & {n for _, n in own[2]})
        if t and t[2] == 0 and held:
            t = None   # the form's own last part names what is still held
        if t and not marked and not (_fits(parts[0], t[0], parts[2], t[2]) or t[2] == 0 and _share(parts[0], t[0]) and _share(parts[0], t[0]) == _share(parts[1], t[1])):
            t = None
        pct = None
        if t is None and (found := _lost_one(parts, own)):
            t, pct = found[:6], found[6]
        if t is None:
            reason = _why_not(parts, own) or reason
            continue
        b, n, a, sign, at, many = t
        got = {'before': b, 'moved': n, 'after': a, 'sign': sign, 'many': many, 'before_pct': _share(parts[0], b), 'after_pct': pct or (_pct_after(parts[2], at, a) if at is not None else _share(parts[2], a) or 0.0), 'box': text[a0:end + 1800], 'rows': '\n'.join(parts), 'moved_box': parts[1]}
        break
    if got is None:
        got = _letter(text)
        if got is None:
            return {'reason': reason if BEFORE.search(text) else 'no form and no sentence that says how many shares moved'}
    if got['sign'] > 0 and got['before'] == 0 and got['moved'] != got['after']:
        return {'reason': reason}
    d = re.search(r'date\s*(?:\(s\))?\s+of\s+[^\n]{0,14}?(?:acqui|sale|dispos|transact)(.{0,900}?)(?:equity\s*share\s*capital|total\s+voting|$)', got['box'], re.I | re.S)
    d = d or re.search(r'date\s*(?:\(s\))?\s+of\s+[^\n]{0,14}?(?:acqui|sale|dispos|transact)((?:(?!\bdate\s*:).){0,260})', got['box'], re.I | re.S)   # the capital's own label is lost: the day still stands beside its label
    near = f'{got["box"][max(0, d.start() - 60):d.start()]} {SIGNED.split(d.group(1)[:60])[-1] + SIGNED.split(d.group(1)[60:])[0]}' if d else got.get('sentence', '')
    ok = lambda ds: [x for x in ds if 0 <= (filed - x).days <= MAX_AGE_DAYS]  # noqa: E731
    days = ok(dates(near)) or (ok(dates(got['sentence'])) if got.get('sentence') else [])
    if not days and (m := re.search(r'mode\s+of(.{0,900}?)(?:share\s+capital|total\s+voting)', got['box'], re.I | re.S)):   # the label itself is misread: the one date between the mode and the capital is the trade's
        days = ok(dates(SIGNED.split(m.group(1))[0]))
    if not days:   # the letter's sentence: "sold ... on December 10, 2026 in the open market", never the day it was received or dated
        f = BEFORE.search(text)
        days = ok(_said_on(text[:f.start()] if f else text))
    if not days:
        return {'reason': 'the day of the trade could not be read'}
    seen = _dated(near)
    if any((filed - a).days > 2 * MAX_AGE_DAYS and re.search(r'\d\s*(?:to|till|until|[-–—]+)\s*$', near[p:q], re.I) for (p, a), (q, _) in zip(seen, seen[1:])):   # CGCL: "28/05/2018 to 21/12/2026"
        return {'reason': 'the purchases or sales of years in one filing: no day for them'}
    days = _lost_digit(days, text, filed)
    mode, market = how(text)
    if mode == 'Pledge' or re.search(r'there\s+is\s+no\s+acquisition\s+or\s+disposal\s+of\s+shares', text, re.I):
        return {'reason': 'only a pledge or another undertaking: no shares moved'}
    if _only_encumbered(got.get('moved_box') or '', got['moved']):
        return {'reason': 'only a pledge or another undertaking: no shares moved'}
    pct, before_pct = got.get('after_pct'), got.get('before_pct')
    if got['after']:
        pct = _by_capital(got, got['after'], pct)
    else:
        before_pct = _by_capital(got, got['before'], before_pct)
    if pct is None or pct > 100:
        return {'reason': 'the share of the company held after it could not be read'}
    moved_pct = round(got['moved'] / got['after'] * pct, 4) if got['after'] else before_pct
    if moved_pct is None:
        return {'reason': 'the share of the company held after it could not be read'}
    owner = promoter(text)
    name = who(text, company)
    return {'reason': None, 'name': f'{name} and others' if name and got.get('many') else name, 'is_promoter': owner, 'mode': mode, 'is_market': market, 'side': 'BUY' if got['sign'] > 0 else 'SELL', 'shares': got['moved'], 'shares_after': got['after'],
            'pct': moved_pct, 'after_pct': pct, 'day_from': min(days), 'day_to': max(days)}


def _only_encumbered(box: str, moved: int) -> bool:
    """The form's row of shares bought or sold says nil and the number stands in its row of shares encumbered or released (Piramal Pharma:
    a lender's release of 14 crore shares is no sale). A nil in the rows for warrants and voting rights says nothing (Symbiotec)."""
    e = re.search(r'encumbered\W{0,3}/?\s*(?:/|invoked|released)', box, re.I)
    if not e:
        return False
    first = re.split(r'\bVRs?\s|voting\s+rights\s*\(|warrants?\s*/', box[:e.start()])[0]
    row = re.split(r'\btotal\s*\(', box[e.start():], flags=re.I)[0]
    return bool(NIL.search(first)) and not counts(first) and not PCT.search(first) and moved in [n for _, n in counts(row)]


def _lost_digit(days: list, text: str, filed) -> list:
    """3/12/2026 for 23/12/2026: a day too early for its filing, printed with one digit, is the form's own signing day where that alone ends
    in the same digit and is in time."""
    if len(days) != 1 or (filed - days[0]).days <= LATE_DAYS or days[0].day > 9 or not re.search(rf'(?<!\d){days[0].day}\s?[./-]\s?\d', text):
        return days
    full = {x for x in dates(text) if x.day > 9 and x.day % 10 == days[0].day and (x.year, x.month) == (days[0].year, days[0].month) and 0 <= (filed - x).days <= LATE_DAYS}
    return list(full) if len(full) == 1 else days


def _by_capital(got: dict, n: int, pct: float | None) -> float | None:
    """The percentage of `n` shares, held against the company's own share count where the form prints it. A scan reads 21.12 as 2.2 (IRM
    Energy): where the count fits another percentage printed in the form and not this one, that other one is right."""
    box, i = got.get('box') or '', 0
    m = re.search(r'equity\s*share\s*capital|total\s+voting', box, re.I)
    whole = [c for _, c in counts(box[m.start():])] if m else []
    real = [n / c * 100 for c in whole if c > n]
    if pct is None or not real or any(abs(x - pct) <= max(.02, .02 * pct) for x in real):
        return pct
    said = {float(x.group(1).replace(',', '.')) for x in PCT.finditer(got.get('rows') or '')}
    right = {q for q in said for x in real if abs(q - x) <= .011}
    return right.pop() if len(right) == 1 else pct


def _why_not(parts: tuple, own: list) -> str | None:
    before, moved, after = parts
    b, a = ({n for _, n in own[i]} for i in (0, 2))
    if any({x + n for x in b} & a and {x - n for x in b} & a for _, n in own[1]):
        return 'one member of the group gave to another: a transfer inside one group'
    if same := {n for _, n in counts(before)} & {n for _, n in counts(after)}:
        if max(same) == max(n for _, n in counts(before)) and max(same) not in {n for _, n in counts(moved)}:
            return 'the holding named is the same before and after: a transfer inside one group'
    if re.search(r'as\s+per\s+(?:the\s+)?(?:annex|table|list|enclos|attach)', before + moved, re.I):
        return 'the figures are only in an annexure'
    if _few(moved) and not own[1]:
        return f'fewer than {MIN_SHARES} shares moved'
    if not own[0] and not own[1] and re.search(r'encumbered.{0,60}?(?:released|invoked)[^\n]{0,40}\s\d{4,}', moved, re.I | re.S):
        return 'only a pledge or another undertaking: no shares moved'
    return None


def _said_on(letter: str) -> list:
    t, out = re.sub(r'\s+', ' ', letter), []
    for m in re.finditer(r'\bon\s+(?:the\s+)?(?=\d|[A-Z][a-z]{2})', t):
        d, said = dates(t[m.end():m.end() + 24]), t[max(0, m.start() - 260):m.start()]
        if d and re.search(r'purchase|acqui|\bsold\b|\bsale\b|dispos|transfer|gift|bought', said, re.I) and not re.search(r'(?:received|receipt|dated|signed|filed|submitted)\W*(?:\w+\W+){0,3}$', said, re.I):
            out.append(d[0])
    return out


FROM_TO = re.compile(r'from\s+([\d,]{3,})\s+(?:equity\s+)?shares\s*\(\s*([\d.]+)\s*%\s*\)\s*to\s+([\d,]{3,})\s+(?:equity\s+)?shares\s*\(\s*([\d.]+)\s*%', re.I)


def _letter(text: str) -> dict | None:
    t = re.sub(r'\s+', ' ', text)
    m = FROM_TO.search(t)
    if not m:
        return None
    b, a = (int(m.group(i).replace(',', '')) for i in (1, 3))
    said = t[max(0, m.start() - 700):m.start()]
    n = abs(a - b)
    if n < MIN_SHARES or not any(c == n for _, c in counts(said)):
        return None
    verb = re.search(r'\b(purchased?|acquired|bought)\b' if a > b else r'\b(sold|disposed|sale)\b', said, re.I)
    s = max(said.rfind('inform you'), 0)
    return {'before': b, 'moved': n, 'after': a, 'sign': 1 if a > b else -1, 'after_pct': float(m.group(4)), 'before_pct': float(m.group(2)), 'box': '', 'sentence': said[s:]} if verb else None


# ---- Reg 31 -------------------------------------------------------------------------------------------------------------------------

KIND = {'creat': 'Creation', 'relea': 'Release', 'invo': 'Invocation', 'revo': 'Release'}
EVENT = re.compile(r'\b(creati\s*on|created?|creat\w{0,4}|relea\s*sed?|invo[ck]ati\s*on|invoked|revocation)\b', re.I)
TABLE = re.compile(r'post\s*event|details\s+of\s+(?:the\s+)?events?|name\s+of\s+the\s+promoter|\(2\)\s*\+\s*\(3\)|already\s+encumbered', re.I)
TABLE_END = re.compile(r'on\s+behalf\s+of|disclosure\s+of\s+reasons?|signature|\*+\s*the\s+names?\s+of\s+all|the\s+names\s+of\s+all\s+the|note\s*:', re.I)


def read_pledges(text: str, filed_on, company: str = '') -> dict:
    """The events of a Reg 31 table, or {'reason': why not}."""
    if re.search(r'not\s+(?:a\s+pledge\s+of,?\s*(?:or\s+any\s+other\s+encumbrance\s+)?over|over)\s+any\s+shares\s+of', re.sub(r'\s+', ' ', text), re.I):
        return {'reason': 'the pledge is over another company’s shares'}
    filed = pd.Timestamp(filed_on).normalize()
    text = re.sub(r'(?<=\d,\d{3})\.0\b(?!\d)', '', text)   # a sheet's 7,100,000.0
    starts = [m.start() for m in TABLE.finditer(text)]
    if not starts:
        return {'reason': 'no pledge table in the filing'}
    out, unread = [], 0
    body = text[starts[0]:]
    e = [m.start() for m in TABLE_END.finditer(body) if m.start() > 400]
    body = body[:e[0]] if e else body
    found, used = [], set()
    for m in EVENT.finditer(body):   # an event has its day beside it; the words of the heading have none, and "Release 30.11.2026 Release" is one event
        if re.match(r'\s*(?:/\s*\w+\s*)*of\s+(?:the\s+)?encumbrances?\s*:', body[m.end():m.end() + 60], re.I):
            continue   # the heading "Details of the creation/release of encumbrance: 18.12.2026, 22.12.2026"
        for lo, hi in ((m.end(), m.end() + 45), (max(0, m.start() - 30), m.start())):
            ds = [(lo + p, d) for p, d in _dated(body[lo:hi]) if lo + p not in used and 0 <= (filed - d).days <= 400]
            if ds:
                used.add(ds[0][0])
                found.append((m.start(), m.end(), KIND[next(k for k in KIND if m.group(1).lower().startswith(k))], ds[0][1]))
                break
    nums = [(p, n) for p, n in counts(_no_dates(body))]
    i = 0
    while i < len(found):
        for k in range(1, len(found) - i + 1):   # one event at a time where each has its own total, else the fewest that share one
            got = _events(found[i:i + k], nums, body, found[i + k][0] if i + k < len(found) else len(body))
            if got:
                out += got
                i += k
                break
        else:
            unread += 1
            i += 1
    if unread or not out:
        out = _by_day(body, filed)   # the word for the event is elsewhere in the row (Paisalo) or lost: the day and the sum tell it
        if not out:
            return {'reason': 'the pledge table’s figures do not add up' if found else 'no pledge event with a day in the filing’s table'}
        found = [(max(0, _dated(body)[0][0] - 60),)]
    row = body[found[0][0]:]   # the heading names every kind itself: "(pledge/ lien/ non disposal undertaking/ others)"
    kind = next((k for k, rule in (('Pledge', r'\bpledged?\b'), ('Non-disposal undertaking', r'non[ -]*disposal|\bndu\b'), ('Lien', r'\blien\b')) if re.search(rule, row, re.I)), 'Others')
    name = _pledger(text, company)
    if any(b['had'] != a['left'] for a, b in zip(out, out[1:])):
        name = None   # rows of different owners: one name would be put on another's shares
    return {'reason': None, 'name': name, 'events': [{**x, 'kind': kind} for x in out]}


def _no_dates(s: str) -> str:
    return DATES[0].sub(lambda m: ' ' * len(m.group(0)), s)


NIL = re.compile(r'(?<![\w.,])(?:nil|0(?:\.0+)?|-{1,2}|–)(?![\w.,])', re.I)


def _events(ev: list, nums: list, body: str, end: int) -> list | None:
    """The events with their shares, where the holding pledged before, each event's own figure and the total after add up.
    An event's figure is taken from its own row, and must be the percentage of the company printed there."""
    before = [x for x in nums if x[0] < ev[0][0]][-2:]
    if not before or len(ev) > 8:
        return None
    plain = _no_dates(body)
    edges = [x[1] for x in ev], [x[0] for x in ev[1:]] + [end]
    rows = [[x for x in nums if a <= x[0] < b][:4] for a, b in zip(*edges)]   # its own row: a page of other owners' holdings can follow
    if not all(rows):
        return None
    sign = [1 if x[2] == 'Creation' else -1 for x in ev]
    starts = ([(before[-1][1], before[-2])] if len(before) == 2 else []) + [(0, before[-1])]
    for had, hold in starts:
        pct = _pct_after(plain, hold[0], hold[1])
        if had > hold[1] or not pct or pct > 100:
            continue
        unit = pct / hold[1]
        ns = []
        for a, b, row in zip(*edges, rows):   # the event's figure stands before the total after it, so the first that fits its percentage
            said = [float(m.group(1).replace(',', '.')) for m in PCT.finditer(plain[a:b])]
            ns.append(next((n for _, n in row if not said or any(abs(n * unit - x) <= .011 for x in said)), None))
        if None in ns:
            continue
        left = had + sum(k * n for k, n in zip(sign, ns))
        rest = [n for row in rows for _, n in row]
        for n in ns:
            rest.remove(n)
        if left >= 0 and (left in rest or left == 0 and had and NIL.search(plain[ev[-1][1]:end])):
            return [{'event': x[2], 'day': x[3], 'shares': n, 'pct': round(n * unit, 4), 'had': had, 'had_pct': round(had * unit, 4), 'left': left, 'left_pct': round(left * unit, 4), 'holding': hold[1]} for x, n in zip(ev, ns)]
    return None


def _by_day(body: str, filed) -> list:
    """The events of a table read from each day in it: before the day stands the holding pledged already, after it the event's shares
    and then the total left. The three must add up to the share, and the two printed percentages must fit the two counts. More pledged
    than before is a creation and less is a release; a row whose own words say the opposite, or one day that does not add up, gives nothing."""
    days = _dated(body)
    plain = body
    for rule in DATES:
        plain = rule.sub(lambda m: ' ' * len(m.group(0)), plain)
    nums = counts(plain)
    out, last, loose = [], None, []
    for i, (p, day) in enumerate(days):
        lo = max(days[i - 1][0] if i else 0, p - 260)
        hi = min(days[i + 1][0] if i + 1 < len(days) else len(body), p + 420)
        after = [x for x in nums if p <= x[0] < hi][:4]
        before = [x for x in nums if lo <= x[0] < p][-2:]
        row = plain[max(lo, p - 40):hi].lower()
        if not after or not before:
            if re.search(r'(?:creat|relea)\w*[^\w]{0,8}$|(?:creat|relea)\w*\s+of\W{0,4}$', plain[max(0, p - 24):p], re.I) and not re.search(r'details', row):
                return []   # an event whose figures are lost: the filing is read whole or not at all
            continue   # the day beside a signature, or in the heading
        if not 0 <= (filed - day).days <= 400:
            return []
        made, freed, seized = 'creat' in row, 'releas' in row, bool(re.search(r'invo[ck]', row))
        got, said = None, [float(m.group(1).replace(',', '.')) for m in PCT.finditer(plain[p:hi])]
        for a, (at, n) in enumerate(after):
            share = _pct_after(plain, at, n) or next((x for to, left in after[a + 1:] if (q := _pct_after(plain, to, left)) for x in said if abs(n * q / left - x) <= .006), None)   # its percentage stands elsewhere in the row
            if not share:
                continue
            fits = lambda m, q: q and abs(m * share / n - q) <= .011 + .006 * m / n  # noqa: E731,B023
            for to, left in after[a + 1:]:
                q = _pct_after(plain, to, left)
                had = next((h for _, h in reversed(before) if h != n and abs(left - h) == n), None)
                if had is None and a == 0 and left == n and made and not freed and q == share and n <= before[-1][1]:
                    had = 0   # nothing was pledged before: the total is the event itself
                if had is not None and fits(left, q):
                    got = (n, had, left, share, q / left)
                    break
                was = _pct_after(plain, next(x for x, h in before if h == had), had) if had else None
                if had and q and was and abs(had * q / left - was) <= .011:   # the event's own percentage is of something else (Tembo: 0.75% for 0.13%), the two holdings' fit
                    got = (n, had, left, round(n * q / left, 4), q / left)
                    break
            if got is None and a == 0 and freed and not made and before[-1][1] == n and _nil_after(plain, at, share, after[1][0] if len(after) > 1 else hi):
                got = (n, n, 0, share, share / n)
            if got:
                break
        if got is None:
            if re.search(r'number\s+of\s+shares\b.{0,200}\breleased\s+on\W{0,3}$', body[max(0, p - 260):p], re.I | re.S):
                continue   # the reason's words (Medplus): "an equal number of shares of ... released on 22.12.2026"
            if EVENT.search(body[max(lo, p - 30):p + 45]):
                return []
            loose.append(day)
            continue
        n, had, left, share, unit = got
        if last is not None and had == last[1] and day < last[0]:
            return []   # one owner's row after row runs forward in time: a day is misread
        up = left > had
        if up and freed and not made or not up and made and not freed or not up and seized and not freed and made:
            return []
        out.append({'event': 'Creation' if up else 'Invocation' if seized and not freed else 'Release', 'day': day, 'shares': n, 'pct': share, 'had': had, 'had_pct': round(had * unit, 4), 'left': left, 'left_pct': round(left * unit, 4), 'holding': None})
        last = (day, left)
    return out if set(loose) <= {x['day'] for x in out} else []   # a day named again in the lender's or the agreement's words is one of the events' own


def _nil_after(plain: str, at: int, share: float, end: int) -> bool:
    """Nothing is left: a nil stands after the released shares' own percentage, before the next owner's row."""
    m = re.search(rf'{share:g}\d*', plain[at:end])
    return bool(m and NIL.search(plain[at + m.end():end]))


def _pledger(text: str, company: str) -> str | None:
    m = re.search(r'encumbrance\s+has(.{0,200}?)(?:details\s+of|date\s+of)', text, re.I | re.S)
    names = []
    if m:
        names = [re.sub(r'been|created|released|invoked|/|\((?:promoter)[^)]*\)', ' ', r, flags=re.I) for r in re.split(r'\n| {3,}', m.group(1))]
    k = re.search(rf'({TITLE}.{{4,60}}?){NAME_END}', re.sub(r'\s+', ' ', text[text.lower().find('sir'):] if 'sir' in text.lower() else text), re.I)
    return next((n for n in (_clean_name(x, company) for x in (*names, k.group(1) if k else None)) if n), None)


# ---- the rows -----------------------------------------------------------------------------------------------------------------------

def read(text: str, row: dict) -> tuple[str | None, list, list]:
    """(reason it was not read or None, stake rows, pledge rows). `row`: a line of `wanted`."""
    day = pd.Timestamp(str(row['broadcast_at'])[:19])
    base = {'symbol': row['symbol'], 'isin': row['isin'], 'company': row['company'], 'broadcast_date': day, 'attachment': row['file_url'], 'listed_on': row['exchange'], 'source': 'filing'}
    first, then = (_stake_rows, _pledge_rows) if row['about'] == 'stake' else (_pledge_rows, _stake_rows)
    reason, a, b = first(text, day, base, row)
    if reason and row['about'] == 'stake' and re.search(r'31\s*\(\s*1\s*\)', text):   # filed under the wrong heading
        r2, a2, b2 = then(text, day, base, row)
        return (None, a2, b2) if r2 is None else (reason, [], [])
    return reason, a, b


def _id(*x) -> str:
    return hashlib.sha256('|'.join(map(str, x)).encode()).hexdigest()[:24]


def _person_id(name) -> str | None:
    return None if not name else 'F' + _id(re.sub(r'[^a-z0-9]', '', str(name).lower()))[:12]


NO_NAME, NO_NAME_OTHER = 'An owner, named in the filing', 'A holder, named in the filing'


def _stake_rows(text, day, base, row):
    x = read_stake(text, day, row['company'])
    if x['reason']:
        return x['reason'], [], []
    if x['is_promoter'] is None and max(x['after_pct'], x['pct']) >= 25:   # a holder this large is seldom an outsider, and the form's own answer is lost
        return 'whether the holder is an owner could not be read', [], []
    if x['name'] is None:
        if not x['is_promoter'] and not x['is_market']:   # it may be a lender's agent, which only the name tells; an agent does not trade in the market
            return 'the holder’s name could not be read', [], []
        x['name'] = NO_NAME if x['is_promoter'] else NO_NAME_OTHER
    buy = x['side'] == 'BUY'
    reg = '29(1)' if re.search(r'29\s*\(\s*1\s*\)', text) and not re.search(r'29\s*\(\s*2\s*\)', text) else '29(2)' if re.search(r'29\s*\(\s*2\s*\)', text) else None
    return None, [{**base, 'event_id': _id(row['event_id'], 'stake'), 'target_company': row['company'], 'transaction_date': x['day_to'], 'trade_date_from': x['day_from'], 'trade_date_to': x['day_to'], 'acquirer_name': x['name'],
                   'acquirer_id': _person_id(x['name'] + (row['isin'] if x['name'] in (NO_NAME, NO_NAME_OTHER) else '')), 'is_promoter': bool(x['is_promoter']), 'regulation': reg, 'action_type': 'Acquisition' if buy else 'Sale', 'mode': x['mode'], 'is_market': x['is_market'],
                   'shares_traded': x['shares'], 'percent_equity_traded': x['pct'] if buy else -x['pct'], 'shares_acquired': x['shares'] if buy else None, 'shares_sold': None if buy else x['shares'], 'shares_after': x['shares_after'],
                   'pct_acquired': x['pct'] if buy else None, 'pct_sold': None if buy else x['pct'], 'post_stake_pct': x['after_pct'], 'broadcast_ts': day}], []


def _pledge_rows(text, day, base, row):
    x = read_pledges(text, day, row['company'])
    if x['reason']:
        return x['reason'], [], []
    return None, [], [{**base, 'event_id': _id(row['event_id'], 'pledge', i), 'promoter_name': x['name'], 'promoter_id': _person_id(x['name']), 'event_type': e['event'], 'encumbrance_type': e['kind'], 'lender': None, 'shares': e['shares'],
                       'pct_of_company': e['pct'], 'event_from': e['day'], 'event_to': e['day'], 'encumbered_shares': e['had'], 'encumbered_pct': e['had_pct'], 'post_event_holding': e['left'], 'post_event_holding_pct': e['left_pct'],
                       'reporting_date': day.normalize()} for i, e in enumerate(x['events'])]


def _another(kept: list, name) -> bool:
    """Whether a trade of the same size on the same day is another person's, given the names already kept. The company and the buyer both
    file one trade, once with the group's holding and once with the buyer's own: only two people each named alone, by names that are not
    alike, are two trades (three owners of RPEL sold 1,45,350 shares each)."""
    n = '' if str(name) in (NO_NAME, NO_NAME_OTHER, 'None', 'nan', '') or str(name).endswith(' and others') else ' '.join(re.sub(rf'^{TITLE}|[^a-z ]', ' ', str(name), flags=re.I).lower().split())
    alike = lambda a, b: not a or not b or set(a.split()) <= set(b.split()) or set(b.split()) <= set(a.split()) or SequenceMatcher(None, a, b).ratio() >= .85  # noqa: E731
    if any(alike(n, x) for x in kept):
        return False
    kept.append(n)
    return True


def tidy(stakes: pd.DataFrame, pledges: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """One row a trade: the company and the buyer both file it, on both exchanges. The earliest filing stays."""
    s = stakes.reindex(columns=STAKE_COLUMNS).sort_values('broadcast_ts', kind='stable')
    s = s.drop_duplicates(['isin', 'shares_traded', 'action_type', 'shares_after'])
    kept: dict = {}
    stay = [_another(kept.setdefault(k, []), n) for *k_, n in zip(*(s[c] for c in ('isin', 'shares_traded', 'action_type', 'trade_date_to', 'acquirer_name'))) for k in [tuple(k_)]]
    s = s[pd.Series(stay, index=s.index, dtype=bool)]
    e = pledges.reindex(columns=PLEDGE_COLUMNS).sort_values('broadcast_date', kind='stable')
    k = ['isin', 'shares', 'event_type', 'event_from', 'encumbered_shares', 'post_event_holding']
    e = e.assign(_nth=e.groupby([*k, 'attachment'], dropna=False).cumcount()).drop_duplicates([*k, '_nth']).drop(columns='_nth')   # two owners in one filing can release the same number on the same day (Shilpa Medicare)
    return s.reset_index(drop=True), e.reset_index(drop=True)


def not_on_market(s: pd.DataFrame) -> pd.DataFrame:
    """Off a scan, "on the market" is not believed where it cannot be so: the owners' purchases and sales of one day are the same shares (they
    passed inside the group), or an owner bought a quarter of the company or more, which needs an open offer. Left blank, the trade stays."""
    if s.empty:
        return s
    owner, n = s['is_promoter'].astype('boolean').fillna(False), pd.to_numeric(s['shares_traded'], errors='coerce')
    keys = [s['isin'], pd.to_datetime(s['trade_date_to'], errors='coerce')]
    bought, sold = (n.where(owner & s['action_type'].eq(a), 0).groupby(keys).transform('sum') for a in ('Acquisition', 'Sale'))
    passed = owner & bought.gt(0) & sold.gt(0) & (bought - sold).abs().le(.01 * sold)
    quarter = owner & s['action_type'].eq('Acquisition') & pd.to_numeric(s['percent_equity_traded'], errors='coerce').ge(25)
    wrong = s['from_scan'].astype(str).eq('True') & s['is_market'].astype('boolean').fillna(False) & (passed | quarter).fillna(False)
    s = s.copy()
    s.loc[wrong.astype(bool), 'is_market'] = pd.NA
    s.loc[wrong.astype(bool), 'mode'] = None
    return s


def no_scans(t: pd.DataFrame | None) -> pd.DataFrame | None:
    """A table without the rows read off a scan: what counts for or against a company waits for an exchange's list (docs/TODO.md, step 4)."""
    return t if t is None or 'from_scan' not in t else t[t['from_scan'].astype(str).ne('True')]


def scanned(r) -> bool:
    """Whether a row was read off a scan (`from_scan`); a row of an exchange's list has no such mark."""
    return str(r.get('from_scan')) == 'True'


# ---- what the exchanges' own lists have by now --------------------------------------------------------------------------------------

def _keys(df: pd.DataFrame, shares) -> list:
    """For each row, the company (its ISIN's first nine characters, and its symbol: NSE's stake list has no ISIN) with the number of shares."""
    n = pd.to_numeric(shares, errors='coerce')
    ids = [df[c].astype(str).str[:9] if c == 'isin' else 'S ' + df[c].astype(str) for c in ('isin', 'symbol') if c in df]
    return [[(i, int(q)) for i in row] if pd.notna(q) else [] for q, *row in zip(n, *ids)]


def without_listed(filed: pd.DataFrame, listed: pd.DataFrame, shares: tuple, when: str, filed_when: str, days: int = 4) -> pd.DataFrame:
    """`filed` less the rows an exchange's list holds: the same company and number of shares, the trade within `days` days."""
    if filed is None or filed.empty or listed is None or listed.empty or when not in listed:
        return filed
    ours = _keys(filed, filed[shares[0]])
    wanted_ = {k for ks in ours for k in ks}
    theirs = pd.to_datetime(listed[when], errors='coerce', format='mixed').tolist()
    have: dict = {}
    for c in shares:
        for d, ks in zip(theirs, _keys(listed, listed[c]) if c in listed else ()):
            for k in ks:
                if k in wanted_ and pd.notna(d):
                    have.setdefault(k, []).append(d)
    gone = [any(pd.notna(d) and abs((x - d).days) <= days for k in ks for x in have.get(k, ())) for ks, d in zip(ours, pd.to_datetime(filed[filed_when], errors='coerce'))]
    return filed[[not g for g in gone]].reset_index(drop=True)


def with_filed(listed: pd.DataFrame, filed: pd.DataFrame | None, kind: str) -> pd.DataFrame:
    """The exchanges' lists plus the filings read the same day that they do not have yet. `kind`: 'stake' or 'pledge'."""
    if filed is not None and 'held_back_reason' in filed:   # the lists have that trade with other figures (insiders_clean/filed_check.py)
        filed = filed[filed['held_back_reason'].ne('exchange_differs')]
    if filed is None or filed.empty:
        return listed
    if kind == 'stake':
        when = 'trade_date_to' if 'trade_date_to' in listed else 'transaction_date'
        filed = without_listed(filed, listed, ('shares_traded', 'shares_acquired', 'shares_sold'), when, 'trade_date_to')
    else:
        filed = without_listed(filed, listed, ('shares',), 'event_from', 'event_from')
    if filed.empty or listed is None or listed.empty:
        return listed if filed.empty else filed
    filed = filed.copy()   # a day the lists keep as text stays text, written their way
    for c in filed.columns:
        if c in listed and pd.api.types.is_datetime64_any_dtype(filed[c]) and not pd.api.types.is_datetime64_any_dtype(listed[c]):
            filed[c] = filed[c].dt.strftime('%d-%b-%Y %H:%M:%S' if c == 'broadcast_ts' else '%Y-%m-%d')
    cols = list(dict.fromkeys([*listed.columns, *filed.columns]))
    return pd.concat([x.dropna(axis=1, how='all') for x in (listed, filed)], ignore_index=True).reindex(columns=cols)


def owners_not_listed(filed: pd.DataFrame | None, trades: pd.DataFrame | None, ref, days: int = 30) -> pd.DataFrame:
    """Owners' trades on the market in the filings read, which the exchanges' insider list does not have yet: one row a company and side with
    the shares, % of the company, number of filings, first and last day traded, who, and the day made public. No price: the forms give none."""
    cols = ['isin', 'symbol', 'company', 'side', 'shares', 'pct', 'filings', 'first', 'last', 'seen', 'people', 'after_pct', 'link', 'scan']
    if filed is None or filed.empty:
        return pd.DataFrame(columns=cols)
    flag = lambda c: filed[c].astype('boolean').fillna(False).astype(bool)  # noqa: E731
    seen, ref = pd.to_datetime(filed['broadcast_ts'], errors='coerce'), pd.Timestamp(ref).normalize()
    x = filed[flag('is_promoter') & flag('is_market') & filed['held_back_reason'].isna() & (seen > ref - pd.Timedelta(days=days)) & (seen < ref + pd.Timedelta(days=2))].copy()
    x['side'] = x['action_type'].map({'Acquisition': 'BUY', 'Sale': 'SELL'})
    a, b = (pd.to_datetime(x[c], errors='coerce').dt.normalize() for c in ('trade_date_from', 'trade_date_to'))
    if trades is not None and len(trades) and {'isin', 'side', 'quantity', 'trade_date_to'} <= set(trades.columns):
        t = trades[trades['isin'].isin(set(x['isin']))]
        day, n = pd.to_datetime(t['trade_date_to'], errors='coerce').dt.normalize(), pd.to_numeric(t['quantity'], errors='coerce')
        one = pd.Timedelta(days=1)
        told = []
        for i, side, q, lo, hi in zip(x['isin'], x['side'], x['shares_traded'], a, b):
            m = n[t['isin'].eq(i) & t['side'].eq(side) & day.between(lo - one, hi + one)]
            told.append(bool(m.eq(q).any() or m.sum() >= .95 * q))
        x, a, b = (z[[not k for k in told]] for z in (x, a, b))
    if x.empty:
        return pd.DataFrame(columns=cols)
    x = x.assign(from_scan=x.get('from_scan'), _a=a, _b=b, _s=pd.to_datetime(x['broadcast_ts'])).sort_values('_s')
    g = x.groupby(['isin', 'side'], sort=False)
    out = g.agg(symbol=('symbol', 'last'), company=('company', 'last'), shares=('shares_traded', 'sum'), pct=('percent_equity_traded', lambda v: float(v.abs().sum())), filings=('event_id', 'nunique'), first=('_a', 'min'), last=('_b', 'max'),
                seen=('_s', 'max'), people=('acquirer_name', lambda v: list(dict.fromkeys(v))), after_pct=('post_stake_pct', 'last'), link=('attachment', 'last'), scan=('from_scan', lambda v: v.astype(str).eq('True').any())).reset_index()
    return out[cols]
