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

## First result, 26 Dec 2026 (run 51910273705)

3,33,048 filings, 3,713 companies, 2,721 sessions from 2016 to 24 Dec 2026. Six months, percent against peers, after costs.

| Signal | Cases | Average | 90% range | 2016-21 | 2022-25 | Median | Ahead of peers | Against same past move | Verdict |
|---|---|---|---|---|---|---|---|---|---|
| Promoter buy within 5% of the 52-week high | 482 | +11.1 | +7.4 to +15.1 | +12.6 | +7.9 | +0.3 | 51% | +8.7 | holds |
| 2+ decision-makers buying within 30 days | 410 | +6.7 | +3.8 to +10.1 | +6.0 | +9.0 | +0.5 | 52% | +6.5 | holds |
| One person buys 0.15%+ of market cap in 30 days | 1,874 | +4.2 | +1.3 to +7.3 | +5.3 | +1.9 | -3.5 | 45% | +4.3 | holds |
| Promoter or 5%+ owner open-market buy (₹25 L+) | 3,124 | +3.7 | +1.9 to +5.8 | +4.8 | +1.8 | -2.4 | 47% | +3.9 | holds |
| Director or KMP under 5% open-market buy (₹25 L+) | 370 | +4.6 | +1.6 to +7.6 | +6.0 | +0.5 | -1.5 | 47% | +4.1 | not shown to work |
| Domestic fund buys in a bulk or block deal | 506 | +2.4 | +0.2 to +4.5 | +0.2 | +3.6 | -0.4 | 49% | +2.2 | not shown to work |
| Promoter buy 30%+ below the 52-week high | 1,202 | +0.7 | -1.6 to +3.6 | +1.0 | +0.2 | -4.8 | 43% | +2.4 | not shown to work |
| Fund sells in a bulk or block deal | 1,809 | +0.3 | -1.6 to +2.1 | -0.5 | +1.0 | -4.1 | 43% | +0.1 | not shown to work |
| Control: companies picked at random | 4,545 | -0.1 | -1.0 to +0.9 | -1.1 | +0.7 | -5.9 | 41% | +0.3 | not shown to work |
| Foreign fund buys in a bulk or block deal | 857 | -1.9 | -4.1 to +0.3 | -1.8 | -1.9 | -5.9 | 43% | -2.6 | not shown to work |
| Director or KMP under 5% open-market sale (₹25 L+) | 1,740 | -2.0 | -3.8 to -0.2 | -0.9 | -4.4 | -3.8 | 43% | -2.6 | not shown to work |
| Promoter or 5%+ owner open-market sale (₹25 L+) | 2,533 | -3.3 | -5.2 to -1.5 | -2.3 | -4.7 | -6.2 | 40% | -3.5 | not shown to work |
| Big investor with a good record so far buys | 113 | -3.7 | -11.5 to +5.0 | -4.0 | -3.5 | -11.5 | 34% | -4.8 | not shown to work |
| Company buys in a bulk or block deal | 2,058 | -6.5 | -9.1 to -3.9 | -7.5 | -5.8 | -13.5 | 35% | -7.5 | not shown to work |
| Individual buys in a bulk or block deal | 2,194 | -6.9 | -9.6 to -4.2 | -8.6 | -5.6 | -15.5 | 34% | -8.6 | not shown to work |
| Big investor without one buys | 791 | -9.5 | -13.1 to -6.1 | -10.9 | -9.1 | -16.8 | 32% | -9.9 | not shown to work |

The control comes out at -0.1 with costs taken, +0.4 before: the measure is sound overall, though it leans by -4.4 in 2016 and -3.4 in 2017.

The present method flattered everything, random picks included (+4.9 at six months where the truth is about nothing): promoter buys
+8.0 became +4.2 before costs, near-high buys +18.4 became +11.6, individuals' deals +11.3 became -6.4.

## Could it be something else? Asked after the result was seen, 26 Dec 2026 (run 51911945321)

None of this changes a verdict or a rule above.

- **Missed price resets.** 2,017 one-day moves over 40% are left; 279 in buyable shares, the rest mostly under Rs 5. Some are real (Yes Bank,
  DHFL, Jet Airways); some look like splits or bonuses we did not adjust (Bajaj Finance 8 Sep 2016, JSW Steel 4 Jan 2017, Avanti Feeds 26 Jun
  2018). With all of them taken out, the four averages move by 0.4 or less (near high 11.5, cluster 6.6, one person 4.1, owner 3.7). Their
  ranges were not worked out again. The old falls still draw wrongly on company pages: open.
- **Strength without an insider.** Any buyable share within 5% of its high, picked at random: +3.5. With a promoter buying: +11.1. Any
  share 30%+ below its high: -3.8; with a promoter buying +0.7: they pick the better of the fallen, not winners.
- **Owner buys that are not near the high**: +2.6 (2,772 cases), +0.7 in 2022-25. The broad signal leans on the near-high ones.
- **A few winners.** Without the best 5% of cases: near high +3.4, cluster -0.2, owner -2.2, one person -2.6. Of baskets of 25 cases drawn at
  random, ahead of peers: near high 89%, cluster 78%, owner 69%, one person 68%, random companies 48%. Too kind: 25 picks bought in
  the same months move together, and these are drawn across ten years.

## Run again with the missed splits corrected, 26 Dec 2026 (run 51913940583)

Reason: the look at the prices (run 51913477714) found splits worded "Fv Splt Frm Rs 10 To Re 1" not read, a bonus and split filed in one line
read as the bonus alone, and demergers filed only as "Scheme Of Arrangement" left out (taken as one here when the ex-date's close is
under 0.75 of the previous close; the live site keeps to filed demergers). 23 splits and 15 demergers more are applied; falls of over 40%
left went from 783 to 748. The other moves have mostly nothing filed near them, or are under Rs 5; rights issues stay unadjusted by rule.

**No verdict changed.** Six months, first run then this one: near high 11.1, 11.2; cluster 6.7, 6.8; one person 4.2, 4.2; owner 3.7, 3.8; director
buy 4.6, 4.5; owner sale -3.3, -3.2; control -0.1, -0.1. Any share 30%+ below its high -3.8, now -5.2 (a new draw of random days as well).
The numbers on the site are this run's.

## Ideas narrowed after the result was seen, 26 Dec 2026 (owner's decision)

The rule set before the test let any kind that held and led by 3 points be "Worth reading". That gave 52 companies. Now only near-high and
cluster buys can be there; plain owner and one-person buys go to research (they made +1.8 and +1.9 since 2022). This choice used the later
years, so those years no longer check it: only what is recorded from here on does. "Near the high" on a card is now read on the day the buy
was made public, as in the test; it was read on today's price.

## Prices checked against the owner's other project, 26 Dec 2026 (runs 51936367577, 51937005548, 51938541628)

`Pareshking/Paresh` keeps its own adjusted NSE closes for every stock an index has listed. 28.5 lakh closes compared in 1,428 shares: 204 moves differed by over
5%. Ours were wrong in most: NSE's foreign-institution window (IL) taken for the price (HDFC Bank 2016), rights issues and dividends of 10%+ left as
falls, bonuses guessed in penny shares where nothing was filed, and 13 actions NSE's list lacks or does not describe. Corrected in the ten-year
history only (`longtest.history_factors`, `KNOWN`); the live site's adjustment is unchanged. 99 are left, 92 of them Hatsun's partly paid share set beside its ordinary
one, the rest under 25% in six shares. **No verdict changed**: near high +11.5, cluster +6.7, one person +4.1, owner +3.8.
The live site still leaves rights issues as falls: open.

## Run again with BSE's splits and bonuses, 28 Dec 2026 (run 52278898371)

Reason: 471 one-day moves over 40% at Rs 5 or more were left in the prices, mostly splits and bonuses of years a company was on BSE alone, of SME
shares, and rights issues listed without terms. With BSE's own action list from 2016 (1,265 splits, bonuses and rights NSE does not list) and the
two rules of `docs/WORKAROUNDS.md`, 170 were left, then BSE prints far from NSE's on both sides were taken out as well. Against the owner's Paresh
file 95 of 28.5 lakh moves differ by over 5%, 87 of them Hatsun's partly paid share. The cleaning of filings had also changed since 26 Dec.

**One verdict changed: one person buying 0.15%+ no longer holds** (+3.8 over ten years, but in 2022-25 +1.6 with a range that touches zero, -0.0
to +3.4). It was already kept out of "Worth reading" (above). The other three hold: near high +11.3 (7.8 to 15.2), cluster +6.5 (3.6 to 9.8),
owner +3.5 (1.7 to 5.5). Director buy +4.3, owner sale -3.0, control 0.0. The numbers on the site are this run's.
