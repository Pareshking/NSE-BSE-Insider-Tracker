# The site's signals on 2010 to 2015, years that had no part in choosing them

Asked 27 Dec 2026 (owner: "Have a data from 2010 onwards so we can have proper Backtest"; "run the 2010 backtest once downloads finish"). **Written before
the first run.** Code: `insiders_clean/old_insider.py`, `scripts/early_test.py` (Price backfill, research = `early-check`, which prints counts of the data and no return, then
`early`; reads only). A rule changed after a result is written here with the reason, and the earlier result stays.

**Why it matters**: every signal was found on 2016 to 2025. These years are the first fair check of them.

## The data

- Insider trades: BSE's own table (`docs/CLEAN_LAYER.md`), each trade once. Prices: NSE, so only companies that traded on NSE, delisted ones included.
- **Public day**: BSE's date plus 7 days. BSE's date is when it was told; of 192 trades found in PDFs of 2010 to 2014, 77% were on its site that day or before and 99% within 7 days.
  Buying a week after the date is late for most, never early for more than one in a hundred. The signal and the 52-week high are read on that day, and the buy is at the next close.
- **Role**: 13(4A) is a promoter, 13(4) a director or officer; the company's own notice (13(6)) names no role, so the person's other filings or BSE's SAST table must. About half of
  market buys come only as such a notice. One whose role stays unknown is not used in the answer. "Officer" was wider in 1992 than KMP is now, so two together may be two managers.
- **Value**: shares times the close of the last trade day. Market cap: shares in issue from holdings and their percentages in the filings nearest in time.
- **Splits and bonuses**: NSE's wording of those years ('Bon 1:1/Fv Spl Rs.5tors.2') needed its own reader; found in the count of the data, before any return was worked out
  (State Bank, Asian Paints and some 20 others would have shown a false fall of 50% to 90%).
- **Left out and counted**: no side, quantity or day; a trade dated after it was told, or told over 180 days late; a mode that does not say market.

## The rules

The site's rule, unchanged from `docs/PORTFOLIO_TEST.md`: a promoter's buy of Rs 25 lakh or more within 5% of the 52-week high, and two or more decision-makers buying within 30 days; 25 equal slots;
six months; 0.25% each way; main board; Rs 10 lakh traded a day; waiting money earns nothing. **From 1 July 2010** (a 52-week high needs half a year of prices) **to 31 December 2015.**
That line is **the answer**, and beside it the same with companies of Rs 500 Cr or more, which is what the site does today.

**It passes if** it beats the Nifty 500, and is ahead of 95% of 200 portfolios of random companies of the same size of trading bought on the same days. If it only beats the
index, small companies did it, not insiders. Being ahead of the middle of random companies also within 5% of their high says whether insiders add to strength.

Shown beside it, not to choose from: near-high alone; two together alone; any insider buy; twelve months; waiting money in the Nifty 500; unknown holders of 5% or more read as owners;
each signal's six months against its peers; each year; and the answer without the 7 days, to show what trusting BSE's date would have claimed.

## What it cannot show

- Whether the signals work now. They faded after 2023, and a good result here does not undo that.
- No check on results, pledges or surveillance lists. No dividends, no tax, no effect of the buying on the price.
- The Nifty 500 before Feb 2012 is from the owner's other project (Pareshking/Paresh, `data/benchmarks.csv`), compared with NSE's own where both exist. No Smallcap 250 before then.
