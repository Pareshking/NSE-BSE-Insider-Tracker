"""Results of the two finished portfolio tests, as the Evidence page shows them. Percent, before tax, dividends left out.

Copied from docs/EARLY_TEST.md (run 52043499798) and docs/PORTFOLIO_TEST.md (runs 51938523690, 51957738478 and 52048804501), which
hold the rules, written before each run. A finished test does not change, so these are not worked out nightly;
tests/test_backtests.py holds them to the two documents. None: not measured."""
from __future__ import annotations

# line: ((a year, worst fall) in 2010-15, the same in 2020-26, a year when begun in 2024)
PICKS, STRONG, SAME_SIZE, BIG, STRONG_BIG, NIFTY = (
    'Insider picks, all sizes', 'Random strong shares, all sizes', 'Random shares, all sizes',
    'Insider picks, ₹500 Cr and up', 'Random strong shares, ₹500 Cr and up', 'Nifty 500')
LINES = {
    BIG: ((13.3, -41), (37.8, -21.7), 10.3),
    STRONG_BIG: ((14.4, None), (30.3, None), 9.5),
    PICKS: ((17.8, -48), (39.1, -29.7), 16.2),
    STRONG: ((16.3, None), (29.8, None), 9.3),
    SAME_SIZE: ((4.3, None), (24.7, None), 4.6),
    NIFTY: ((8.1, -32), (13.3, -38.3), 6.8),
}
# percent of 200 random strong portfolios the picks beat: 2010-15, 2020-26, begun in 2024
AHEAD_BIG, AHEAD_ALL = (37, 98, 57.5), (68.5, 98, 84.5)

# year: (insider picks of all sizes, Nifty 500); 2010 from July, 2026 to 24 Dec. 2016 to 2019 were not run as a portfolio.
YEARS = {2010: (4.6, 12.6), 2011: (-33.9, -27.2), 2012: (37.4, 31.8), 2013: (-6.4, 3.6), 2014: (102.3, 37.8), 2015: (37.0, -0.7),
         2020: (62.5, 16.5), 2021: (70.0, 30.2), 2022: (27.9, 3.0), 2023: (59.8, 25.8), 2024: (48.3, 15.2), 2025: (11.1, 6.7),
         2026: (7.7, -0.9)}
