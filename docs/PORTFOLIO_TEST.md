# A portfolio of the site's signals from 2020, against the Nifty 500

Asked 26 Dec 2026 (owner: "can we run portfolio from 2020 using 20-30 stocks, equal weight and see if it beats the nifty 500?"). **Written before the
first run.** Code: `insiders_clean/portfolio_test.py`; run by the Price backfill workflow, research = `test` (it runs with the ten-year test, on the same prices and events). A rule changed after a result is
written here with the reason, and the earlier result stays.

## The rules

- **What it buys**: what "Worth reading" lists: a promoter's buy near the 52-week high on the day it was made public, and two or more
  decision-makers buying. Events, entry and "buyable" as in `docs/LONG_TEST.md` (first close after the public day).
- **25 slots, equal weight**: each buy is 1/25 of the portfolio that day. Not rebalanced. More names than slots: the near-high buy first, then
  the larger. Fewer names: the slot stays empty; money waiting earns nothing. Nothing weaker is bought to fill it.
- **Six months** (126 sessions), then sold, whatever happened. That is the horizon the ten-year test decides on.
- 0.25% cost each way. From the first session of 2020 to the last we hold. A share that stops trading is sold at its last price.
- Compared with the Nifty 500 **price** index; ordinary dividends are left out of both.

This first line is **the answer**. The rest is shown to see how fragile it is, not to pick the best: 20 and 30 slots; twelve months; waiting money in the
Nifty 500; after tax; near-high buys alone; all four kinds that held; without its five best trades.

## Is it the insiders?

Beating an index of large companies with small ones proves nothing about insiders. So 200 portfolios buy on the same days, in the same number, random
companies that traded about as much; and 200 more do so with companies that were also within 5% of their high. The insider portfolio must be ahead of
most of the second kind for the insiders to have added anything.

## What it cannot show

- **The signals were chosen on 2016 to 2025, and most of those years are in this test.** It is a picture of what the choice would have done, not a
  fresh check of it. Only what the site records from now on is.
- The site's other checks (falling revenue, pledges, surveillance lists) have no history before 2025 and are not applied.
- Every buy is made at the close with no effect on the price. NSE companies only.

## First run, 26 Dec 2026 (run 51936989391)

37.6% a year against 13.3% for the Nifty 500 and 20.4% for the Smallcap 250. **Not usable as it stands**: the stored filings end in December 2025, so it bought
nothing in 2026 and ended in cash; and it held SME shares, whose lots Rs 1 lakh often cannot buy and whose splits NSE's main list leaves out. Added after
seeing it, for those reasons: this year's filings from the site's own table; the same portfolio without the SME board, which is what the owner could have
bought and becomes the line to read; the names in a random order when slots are short; a start in each year; a look at every trade with a day of over 30%.
The rules of what is bought, how much, for how long and at what cost are untouched.
