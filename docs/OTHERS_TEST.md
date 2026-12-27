# Everyone who is not an insider: rules set before the result

Asked 27 Dec 2026 (owner: "So we are giving no value to MF, FII, Private Placement, large deals outside promoter etc at zero face value? Have you checked what data we
already have ? How useful it is ? Their Backtest?"). **Written before the first run**; only row counts had been seen. Code: `scripts/others_test.py` (Price backfill,
research = `others`; reads only). A rule changed after a result is written here with the reason, and the earlier result stays.

## What is held, and how far back it can be tested

| Data | Held from | Test |
|---|---|---|
| Bulk and block deals (NSE) | 2010 | `docs/LONG_TEST.md` and `docs/FRAMEWORKS.md` did 2016 on; **2010 to 2015 is new here** |
| Stake filings by outsiders (SAST Reg 29, BSE) | 2010 (2016 to Sep 2025 saved for this) | Long |
| Preferential issues, QIPs, rights (NSE's lists) | **Jun 2023** (NSE's lists asked from 2016: nothing before Dec 2022) | Six months, 2023-24 and 2025 on; who was allotted and the price at approval only from Apr 2025 |
| Mutual fund month-end portfolios | Oct 2025, 13 months of changes | Short |
| FPI and mutual fund holding, by quarter | Sep 2025, four changes | Short |
| Promoter pledges | Sep 2025 | Short |
| Buybacks | Nov 2025 | Short |
| FPI, DII and mutual fund flows, whole market | Oct 2025 | None: one line for the market, too short for a rule about when to buy |

## The measure

The ten-year test's (`docs/LONG_TEST.md`), unchanged: bought at the first close after the public day; against the shares that traded about as much that day; buyable at Rs 10 lakh a day;
0.5 points off a buy, none off a reason to stay out; one case per company and signal in 21 sessions. Second comparison: peers with the same past six months' move.

- **Long signals: six months decides.** On 2016 to 2025 a signal **holds** when it beats peers in both 2016-21 and 2022 on, 30 cases or more in each, the 90% range above zero in both, and the
  same-past-move average too. On 2010 to 2015 it holds when the same is so of those years as a whole. A reason to stay out holds when the same is below zero.
- **Placements, QIPs and rights** have three and a half years, so the same rule is put to 2023-24 and 2025 on instead (changed 27 Dec 2026 when NSE's lists turned out
  to begin in 2023; no return had been seen). Passing it is weaker than ten years, and the page must say so.
- **Short signals: three months decides**, whole months redrawn. **"Early sign"** when there are 30 cases or more, the average is 3 points or more ahead, the 90% range is above zero, and the
  same-past-move average is too; below zero for a reason to stay out. It is one market, about a year. Nothing short can "hold", and nothing short can put a company on "Worth reading".
- About thirty lines are read, so one or two pass by luck.

## The signals

**Placements** (approval = NSE posts the in-principle approval; done = it posts the listing). Approved: to promoters; to outsiders; to both. Done: price at or above the last close; 20% or more below
it (a warrant turned into shares after a rise is here too, and cannot be told apart in the old list). Short: approved with a mutual fund, insurer, pension fund or AIF among the names; with a foreign fund;
approved at or above the last close; 10% or more below it. **QIPs** done; short: mutual funds took a quarter or more of it. **Rights issues** done.

**Stakes.** An outsider's filing (not promoter, lender or law firm) of a market purchase: by a fund; by anyone else; the first above 5%. A market sale by a fund; by anyone else. BSE's date plus 7 days in
the old table, as in `docs/EARLY_TEST.md`; the filing's own day in the live one.

**Deals, 2010 to 2015**: the five of the ten-year test (Indian funds, foreign funds, individuals, companies, funds selling).

**Mutual funds, month end** (public on the 12th of the next month; index funds out): two or more houses new to the share; the first house in; houses net bought 0.5% or more of the company; net sold 0.5% or more;
five more houses adding than cutting. **Quarter end** (public the day filed): foreign holding up one point or more; down; mutual fund holding up one point or more; down.
**Pledges**: created; released. **Buyback**: from the ex-date. **Insiders and funds**: an insider buy (any kind) where the last published month had funds net buying 0.1% or more of the company, and where it had not.

**Indian funds' deals as a portfolio**, since they led 2024 to 2026 (`docs/FRAMEWORKS.md`): Rs 500 Cr or more, 25 slots, six months, waiting money in cash, from Jul 2010, 2020 and 2024, against 200
portfolios of random companies of the same size of trading, and of random ones also within 5% of their high.
**It earns a place beside insiders** if it beats the Nifty 500 from 2010 and from 2020, and is ahead of 90% of the random strong ones in both.

## The result (27 Dec 2026, run 52106985715, the first run that printed a return)

**By the rules above nothing here passes.** Indian funds' deals come closest and are the only buying besides insiders' worth a list, as a thing to watch. The strongest finding is a warning:
**a bulk or block purchase by an individual or an ordinary company was followed by a lag in every stretch of sixteen years.**

Six months, points against peers after costs (90% range):

| Deals | 2010-15 | 2016-21 | 2022-26 | Reading |
|---|---|---|---|---|
| Indian funds buy | +5.3 (-0.2 to 11.3), 121 | 0.0 (-4.3 to 4.2), 170 | **+3.8 (1.7 to 5.7)**, 384 | Not in 2016-21, so it does not hold |
| Foreign funds buy | -2.6 (-5.1 to -0.3), 387 | -1.7, 364 | -1.0, 554 | No |
| Individuals buy | **-7.6 (-12.0 to -3.4)**, 410 | **-8.4 (-10.9 to -5.7)**, 912 | **-5.7 (-9.3 to -2.0)**, 1,456 | A warning (read as one after the result; it was listed as a buy) |
| Companies buy | -2.6 (-5.2 to 0.3), 607 | **-6.0 (-9.9 to -2.2)**, 848 | **-6.7 (-9.6 to -3.7)**, 1,405 | The same, weaker before 2016 |
| Funds sell | -3.3 (-6.3 to -0.4), 617 | +0.1, 806 | +1.3, 1,105 | Held in 2010-15 only: no |
| *Random companies* | -0.1 | -1.0 | +0.7 | |

| Stake filings by outsiders, market | 2010-15 | 2016-21 | 2022-26 | |
|---|---|---|---|---|
| Fund buys | -1.8 | -0.9 | -1.6 | No |
| Other outsider buys | +2.1 (-1.1 to 5.6) | +3.4 (0.1 to 7.6) | +3.3 (-1.5 to 8.4) | Same sign three times, too uncertain |
| First above 5% | +0.3 | -1.4 | +0.1 | No |
| Fund sells / other sells | +1.2 / +2.2 | +1.0 / +5.6 | +1.8 / +0.2 | No |

| Placements, QIPs, rights | 2023-24 | 2025-26 | |
|---|---|---|---|
| Approved, to promoters | **+27.4 (7.5 to 51.1)**, 44 | +6.0 (-3.0 to 15.1), 60 | Not in both. Over all 104: +15.0, but the middle case -0.8: a few large winners |
| Approved, to outsiders | -10.9 (-15.3 to -7.0), 122 | +5.3 (-3.9 to 14.0), 125 | Changes sign: no |
| Approved, to both | +3.4, 129 | +3.9, 109 | No |
| Done, at or above the last close | -9.1, 97 | -4.3 (-8.2 to -0.2), 231 | No, and behind in both: a price above the market is not a vote of confidence here |
| Done, 20%+ below | +6.7, 293 | +3.5, 216 | No (mostly warrants turned into shares after a rise) |
| QIP done | -2.2, 137 | +4.4, 51 | No |
| Rights done | -4.7, 52 | +1.3, 64 | No |

**About a year only, three months against peers.** Mutual funds' month end: two or more houses new -0.8 (548 cases); first house in +2.2 (-1.7 to 15.1); bought 0.5%+ of the company -0.3 (668); sold 0.5%+ +0.9;
five more houses adding than cutting -1.4 (-2.9 to -0.2), and -3.9 at six months: what most houses are adding has already run. By quarter, foreign holding up a point +3.6 but +1.1 against the
same past move, down -0.3; mutual fund holding up +1.9, down +2.9: two quarters are too few for a range. Pledge created -0.5, released +0.1. Buyback -3.5 (31). An insider buy with funds also buying that
month -0.1 (30), without +3.5 (372): **funds buying too does not make an insider buy better.** Early signs by the rule: approved 10%+ below the last close +7.0 (101), promoters' placements +7.6 (48),
Indian funds' deals +3.2 (140). About thirty lines were read, so one or two of these are luck.

**Indian funds' deals as a portfolio**, Rs 500 Cr or more, waiting money in cash:

| From | a year | worst fall | Nifty 500 | Smallcap | ahead of random, same size of trading | ahead of random, also near their high |
|---|---|---|---|---|---|---|
| Jul 2010 to 2015 | 6.5 (7 names held of 25) | -17 | 8.1 | 13.0 | 96.5% | 30.5% |
| 2020 | 18.9 | -18 | 13.3 | 20.4 | 95.5% | 72% |
| 2024 | 15.0 | -19 | 6.8 | 8.2 | 99.5% | 96.5% |

It fails the rule (behind the Nifty 500 from 2010; not ahead of 90% of strong shares from 2010 or 2020). For comparison the insiders' rule from 2024 made 10.3 and was ahead of 57.5% of the strong ones
(`docs/PORTFOLIO_TEST.md`), so **since 2024 the funds' deals did better than the signal the site leads with.** Neither is proven.

**Limits.** Placement dates are NSE's posting, weeks after the board first announced it, so the first move is missed. A third to a half of the old stake filings are of companies not on NSE. An offer price is as
filed; a few are unit errors and are left out by a cap of +400%. The type of a client is read from its name.
