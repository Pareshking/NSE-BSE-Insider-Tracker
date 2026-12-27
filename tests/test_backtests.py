"""The portfolio results on the Evidence page are those of the documents that hold the tests."""
from pathlib import Path

from insiders_clean import backtests as b

DOCS = Path(__file__).resolve().parent.parent / 'docs'
EARLY, LATE = (DOCS / 'EARLY_TEST.md').read_text(), (DOCS / 'PORTFOLIO_TEST.md').read_text()


def _row(text, start):
    line = next(x for x in text.splitlines() if x.startswith(start))
    return [c.strip().replace('*', '') for c in line.strip('|').split('|')][1:]


def test_years_are_the_documents():
    e, n = _row(EARLY, '| All sizes | 4.6'), _row(EARLY, '| Nifty 500 | 12.6')
    assert [(float(x), float(y)) for x, y in zip(e, n)] == [b.YEARS[y] for y in range(2010, 2016)]
    e, n = _row(LATE, '| **Main board only**')[2:], _row(LATE, '| Nifty 500 | 13.3')[2:]
    assert [(float(x), float(y)) for x, y in zip(e, n)] == [b.YEARS[y] for y in range(2020, 2027)]


def test_lines_are_the_documents():
    small, big = _row(EARLY, '| All sizes (the answer)'), _row(EARLY, '| Rs 500 Cr or more (the site today)')
    assert small[:2] == ['17.8%', '-48%'] and big[:2] == ['13.3%', '-41%']
    assert small[2] == '8.1% (worst fall -32%)' and small[3] == '99.5% (middle 4.3%)'
    assert small[4] == '68.5% (middle 16.3%)' and big[4] == '37% (middle 14.4%)'
    assert _row(LATE, '| **Main board only**')[:2] == ['39.1', '-29.7'] and _row(LATE, '| Nifty 500 | 13.3')[:2] == ['13.3', '-38.3']
    assert _row(LATE, '| Near-high and together')[2:4] == ['37.8', '-21.7']
    assert 'same size of trading: 24.7 a year' in LATE and 'within 5% of their high: 29.8' in LATE
    assert 'ahead of 98% of them' in LATE and 'Begun in 2024: 16.2 against 6.8' in LATE
    assert b.LINES[b.PICKS] == ((17.8, -48), (39.1, -29.7), 16.2) and b.LINES[b.BIG] == ((13.3, -41), (37.8, -21.7), None)
    assert b.LINES[b.NIFTY] == ((8.1, -32), (13.3, -38.3), 6.8)
    assert b.LINES[b.STRONG][0][0] == 16.3 and b.LINES[b.STRONG][1][0] == 29.8 and b.LINES[b.SAME_SIZE][0][0] == 4.3 and b.LINES[b.SAME_SIZE][1][0] == 24.7
    assert (b.STRONG_BIG_2010, b.AHEAD_OF_STRONG_BIG_2010, b.AHEAD_OF_STRONG) == (14.4, 37, {'2010-15': 68.5, '2020-26': 98})
