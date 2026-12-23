# Risk Radar Expansion Plan

## Day 1: pull net income and operating cash flow

`day1_pull_income_cashflow.py` downloads two numbers for each ticker, for the 3 most recent fiscal years:

- `NetIncomeLoss`, the profit on the income statement
- `NetCashProvidedByUsedInOperatingActivities`, the cash from operations on the cash flow statement

It prints a table (values in billions of USD, or millions for small numbers) and writes the raw result to JSON. It does not compute ratios or flags. Day 2 does that.

### Run it

```
python expansion/day1_pull_income_cashflow.py                 # 5 default tickers
python expansion/day1_pull_income_cashflow.py TGT MSFT        # your own tickers
python expansion/day1_pull_income_cashflow.py --out out.json  # choose the JSON path
python expansion/test_day1_pull.py                            # offline tests
```

It needs only Python 3 and the standard library. Default output is `expansion/day1_output.json`.

### Where the numbers come from

The SEC's free XBRL API: `https://data.sec.gov/api/xbrl/companyfacts/CIK##########.json`. Tickers are turned into CIK numbers using `https://www.sec.gov/files/company_tickers.json`. The script sends the same User-Agent as `SEC_HEADERS` in `app.py` and waits 1 second between company downloads.

### How the data is cleaned

- Only 10-K facts with `fp == FY` and a duration of about one year are kept. Quarterly, 6-month and 9-month figures are dropped.
- The same year appears in several later 10-Ks. Facts are grouped by period end date and the most recently filed one wins.
- The fiscal year comes from the period end date, not the filing date. Years ending in January or the first days of February (Walmart, Target) are named after the year before.
- If the main tag is absent, fallback tags are tried. If none has data, the table says so instead of showing zeros.
- Signs are kept. A negative operating cash flow stays negative.

### Known quirks

- Walmart's net income is the amount attributable to Walmart, which is lower than its "consolidated net income" line because that line includes minority holders.
- A ticker can point to a new holding company with no history. In the SEC list, `XOM` currently maps to "ExxonMobil Holdings Corporation", so it shows a "no annual data" note. The default list uses `CVX` for energy instead.
