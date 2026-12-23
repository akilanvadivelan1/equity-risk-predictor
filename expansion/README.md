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
- The fiscal year label is the one the company uses itself (see "Fiscal year labels" below).
- If the main tag is absent, fallback tags are tried. If none has data, the table says so instead of showing zeros.
- Signs are kept. A negative operating cash flow stays negative.

### Fiscal year labels

Each company names its own fiscal years, and no date rule fits all of them. Walmart calls the year ending 2025-01-31 "fiscal 2025". Target calls the year ending 2025-02-01 "fiscal 2024". Home Depot (ending 2025-02-02) also says "fiscal 2024", and Nvidia (ending 2025-01-26) says "fiscal 2025".

The SEC data carries an `fy` field on every fact, naming the fiscal year of the 10-K the fact came from. A year shows up again as a comparison column in later 10-Ks, and those copies carry the later report's `fy`. So the label is the `fy` from the earliest filed 10-K that reports that period end, which is the report about that year. If `fy` is missing, the old date rule is used as a fallback (January or the first week of February is named after the year before).

Result: Walmart, Nvidia and similar companies now show the year their own filings use. Target and Home Depot were already labeled the way they label themselves, and still are.

### Known quirks

- Walmart's net income is the amount attributable to Walmart, which is lower than its "consolidated net income" line because that line includes minority holders.
- A ticker can point to a new holding company with no history. In the SEC list, `XOM` currently maps to "ExxonMobil Holdings Corporation", so it shows a "no annual data" note. The default list uses `CVX` for energy instead.

## Day 2: Sloan accrual ratio and the cash-below-profit flag

`day2_sloan_accruals.py` reuses the Day 1 download and cleaning code (`fetch_json`, `load_cik_map`, `extract_company`) and adds total assets (the `Assets` tag). It prints one row per ticker and fiscal year.

### Run it

```
python expansion/day2_sloan_accruals.py                # same 5 default tickers as Day 1
python expansion/day2_sloan_accruals.py TGT NVDA BAC   # your own tickers
python expansion/test_day2_sloan.py                    # offline tests
```

### The idea

Net income is an accounting opinion. A sale counts when it is made, even if the customer has not paid. Operating cash flow is the cash that actually arrived. The difference is called accruals:

- accruals = net income - operating cash flow
- Sloan accrual ratio = accruals / average total assets
- average total assets = (assets at this year end + assets at last year end) / 2

Dividing by average assets scales by company size, as in the Variable Measurement section of Sloan (1996). A high positive ratio means a lot of profit is not backed by cash. Sloan found those profits tend to fade in later years. A negative ratio means cash is higher than profit, which is the healthy direction.

### Cash flow method versus Sloan's balance sheet method

Sloan (1996) calculated accruals from changes in current assets, cash, current liabilities, debt due soon, taxes payable and depreciation. That takes about six tags that companies fill in differently. This script uses net income minus operating cash flow, which needs two tags every company reports. The two agree except when a company buys or sells businesses. Hribar and Collins (2002) showed the cash flow method handles that case better.

### One extra year of assets

Averaging needs last year's assets. So the script pulls 4 year-ends of `Assets` to show 3 years of ratios. The oldest year shown uses the 4th year-end only as its "last year" number. A year-end must be 350 to 380 days before the current one to count. If the SEC data has a gap, the ratio shows `n/a` and the script does not substitute an older year.

### The 80 percent flag

`FLAG` appears when operating cash flow is below 80 percent of net income. Exactly 80 percent is not flagged. The table also shows Cash/NI (operating cash flow divided by net income) so you can see how close a company is.

**Zero or negative net income.** The status is `n/m (loss)` (not meaningful), not a flag. A percentage of a negative number is misleading. Example: net income of -100 and operating cash flow of -90. The test "-90 is below 80 percent of -100, which is -80" would call that a flag, yet the company burned less cash than it lost. The loss is already visible in the table. The Sloan ratio is still computed for loss years.

### Banks, insurers and brokers

For these companies the status is `n/m (financial)` and the Sloan ratio column shows `n/m`. Reason: a bank's loans and deposits run through operating cash flow. In the Day 1 output, JPMorgan had operating cash flow of about -$148B against $57B of net income in FY2025. A naive 80 percent rule would flag every bank every year, and the flag would say nothing about profit quality.

How a company is recognized: by tags, not by name. If the company has annual data under any of `Deposits`, `InterestAndDividendIncomeOperating`, `LoansAndLeasesReceivableNetReportedAmount`, `PremiumsEarnedNet` or `PolicyholderBenefitsAndClaimsIncurredNet`, it is treated as financial. The list is `FINANCIAL_TAGS` in the script. I chose tags over a ticker list because a ticker list goes stale and misses banks nobody thought of. The trade-off: a non-bank that reports one of these tags (for example a retailer with a bank subsidiary) would be marked `n/m`. That error hides a check, it does not create a false alarm. The underlying numbers are still printed, so you can read them.

### Reading the output

- `FLAG`: cash below 80 percent of profit. A reason to read the filing, not proof of a problem. One-time gains (like a spin-off gain in net income) can cause it.
- `ok`: cash is at least 80 percent of profit.
- `n/m (loss)` and `n/m (financial)`: the test does not apply, see above.
- Missing data shows `n/a`, never a zero.
