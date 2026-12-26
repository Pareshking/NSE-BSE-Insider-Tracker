# The ten-year test: rules set before the result

Written 26 Dec 2026, before the first run (owner: "save the prices and deals and run the first test"; "also check if that method is
correct"). Code: `insiders_clean/longtest.py`, `scripts/research_test.py` (Price backfill workflow, research = `test`). A change to a rule
below after a result has been seen is written here with its date and the reason, and the earlier result stays in the table.

## Is the site's present method correct?

`insiders_clean/track.py` enters at the close after the filing was public, which is right, and takes costs. Read on 26 Dec for use on ten
years, it has these faults. The run prints each one's effect (`audit`).

| # | Fault | Effect | Here |
|---|---|---|---|
| 1 | Only companies worth Rs 100 Cr or more **today** count | Companies that collapsed or left are not in the record | Every company that traded on the day |
| 2 | The exit needs a trade on that exact session | A suspended or delisted stock drops out of the average | The last price it traded at; how many stopped is shown, and the result if each were worth nothing |
| 3 | Judged against Nifty 500 (or a size index by **today's** size) | A small-cap rally or fall reads as the signal | The average of the shares that traded about as much that day (five groups by 60-session traded value) |
| 4 | The verdict reads the median only | A few large winners are most of the return, and one buys the average, not the median | The average decides; the median is shown |
| 5 | Token buys are judged on today's market cap | A later rise changes a past event | Market cap on the day |
| 6 | A symbol is looked up in today's list | A reused or renamed symbol is another company; a dead one is no company | Symbol and date, in that day's price file |
| 7 | A company that split twice keeps only one earlier ISIN's prices | Its line starts late | One line per issuer and share class (the first nine characters of the ISIN) |
| 8 | The range of error treats every case as separate | Cases of one quarter move together, so the range is too narrow | Whole quarters are redrawn |

**All eight are corrected on the live site too** (owner, 26 Dec: "we need to fix everything"; "everything means everything"), before any result of
this test was seen: 1, 2, 3, 4, 8 in `track.py` (one measure for both, `panel.py`), 5 in `signals.eligible`, 6 in `symbols.py` and
`securities.py`, 7 in `adjust.bridge_isins`. The live record redraws whole months, having too few quarters. Its cost rose to 0.5 points.
The forward record's rows are untouched; their outcomes are measured the new way. The model basket keeps the rules it began with.

Kept as it is: cleaning rules (`insider.py`, `deals.py`), the splits, bonuses and demergers rule (`adjust.py`), one event per company per
signal in 21 sessions. Not adjusted, as on the site: rights issues and dividends (peers are treated the same).

## What is tested

Insiders: the signals of `track.SIGNALS` whose data reaches back (not "after results": no results dates before 2025; the promoter-group list
does not reach back either, so a member filed under another category is read as filed).
Others, from NSE bulk and block deals, a net buy of Rs 25 lakh or more, market makers and same-day round trips out:
domestic funds; foreign funds; individuals; companies; funds selling. A client who files as an insider of the same company up to ten days
after the deal is an insider there, not an outside investor.
**Big investors** are never a list of today's famous names. On each day a non-fund buyer with five or more earlier deals whose three months
are over is *proven* when those beat their peers by over 5 points on average and more often than not; the rest are *unproven*.

- Buyable: median daily traded value of Rs 10 lakh or more over 60 sessions, traded on 40 of them, not locked at the upper band at entry.
  Entry is the first close after the public day on which it traded, within five sessions.
- 1, 3, 6 and 12 months. **Six months decides**; the others are shown.
- Returns are cut at +300% for cases and peers alike. Buys pay 0.5 points for the round trip (many are small).
- Second comparison: peers also matched on the past six months' move, since insiders buy what has fallen.

## What counts as working

Rules are judged on 2016-2021 and then once on 2022-2025. A buy signal **holds** when its six-month average beats its peers in both parts
with 30 cases or more and the 90% range above zero in both, and beats the peers with the same past move in both. A sale holds when the same is below zero.
Anything else is **not shown to work**, including one that did well overall. On Ideas a kind that holds must also be 3 points or more ahead at six
months to be "Worth reading"; a kind only our own year covers, 10 (as before). About fifteen signals are tried, so one may pass by luck: a pass
is a reason to rank by it and keep recording forward, not a promise.

A control of 5,000 random companies and days is measured beside them: it must come out at about nothing before costs, or the
measure itself is wrong.

Weak points that remain: NSE filings and deals only (a BSE-only company is not here); the site's own rules were set in late 2026 with
events from October 2025 in view, so the last quarter of the second part is not untouched; size is judged by traded value because NSE's
market-cap file starts about the beginning of 2024.
