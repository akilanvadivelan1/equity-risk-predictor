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

#### How a company is recognized as financial

A company is treated as financial only when banking, insurance or brokerage is its **main business**. Having a finance arm, or reporting a loan or lease receivable, is not enough. Two general tests are used, and either one is enough. There is no list of tickers.

1. **SIC code.** The SEC gives every company an industry number (SIC), found in `https://data.sec.gov/submissions/CIK##########.json`. Codes 6000 to 6499 are banks, credit companies, brokers, exchanges and insurers (including insurance agents). This is the first test because it describes what the company mainly does. It is one extra download per ticker. Real estate trusts (6500 to 6799) are not included, their cash flow is ordinary.
2. **Size test, used when the SIC code is missing or unhelpful.** A bank is mostly deposits and an insurer is mostly premiums, so the script asks how big those are. The company is financial if deposits are at least 25 percent of total assets (real banks are about 30 to 75 percent) or insurance premiums are at least 25 percent of total revenue. A tag only counts if it has a value within 400 days of the company's latest balance sheet, so a tag dropped years ago is ignored.

Why this combination. The old rule said "any bank type tag means financial", so one stray tag was enough. Cisco files `LoansAndLeasesReceivableNetReportedAmount` for the financing of its own equipment, and Deere files a small insurance tag, so both were hidden as `n/m`. SIC is a single judgment about the whole company, and it was made for exactly this question. The size test needs several numbers to be large at once, so a single leftover tag cannot trigger it. Using both means a company with an odd SIC code or a failed SIC download is still caught. If the SIC download fails, the script quietly uses the size test alone.

Each financial company prints the reason, for example `JPM is treated as financial because SIC code 6021`.

Known gap: asset managers and insurance agents are in the SIC range (62xx and 64xx) even though their cash flow is fairly ordinary. They show `n/m`. That hides a check, it never creates a false alarm.

#### Mixed companies: Deere, GM, Ford, Caterpillar, Cisco

These are industrial companies with a captive finance arm (a lending company that finances the customers who buy their products). They are treated as **not financial**, so they get a real Sloan ratio, a real cash flag and a real DSRI. What that means for the numbers:

- Net income, operating cash flow and total assets are the consolidated totals. They **include** the finance arm. The finance arm's loans make total assets much bigger (GM and Ford show assets above 250B on sales of 150B to 190B), so the Sloan ratio is spread over a larger base and looks closer to zero than it would for the factory alone.
- Operating cash flow includes the finance arm's cash from interest and fees. Loans made to customers are usually in investing cash flow, so they mostly do not distort it, but the cash/profit ratio can still look odd. GM's cash is about 10 times its profit in FY2025. Profit was low that year, and the finance arm is part of the consolidated cash number, so read that ratio with care.
- Day 3 sales is whatever total revenue tag the company files, which usually includes finance income (Deere's `Revenues`, GM's net sales tag). Day 3 receivables are trade receivables only. Financing receivables are a separate line and are **not** included. So DSRI says how fast the factory's own customers pay, and says nothing about the loan book.
- A weakening loan book at Deere, GM, Ford or Caterpillar will not show up in these numbers.

Not decided by the script: a company like Deere could be argued either way. Industrial sales are still most of its revenue, so it is treated as industrial and the limits above are stated here instead.

### Known gap (from Day 1)

Caterpillar and Ford show `n/a (missing data)` rows in Day 2 for some years. The Day 1 code takes the first net income tag that has any annual data, and Caterpillar's `NetIncomeLoss` stops in 2010 while Ford's has gaps, so the newer years are missing. This is not caused by the financial test and is not fixed here.

### Reading the output

- `FLAG`: cash below 80 percent of profit. A reason to read the filing, not proof of a problem. One-time gains (like a spin-off gain in net income) can cause it.
- `ok`: cash is at least 80 percent of profit.
- `n/m (loss)` and `n/m (financial)`: the test does not apply, see above. The table prints why each financial company was recognized.
- Missing data shows `n/a`, never a zero.

## Day 3: Days Sales in Receivables Index (DSRI)

`day3_beneish_dsri.py` reuses the Day 1 download and cleaning code and the Day 2 financial-company check (SIC code plus size test). It prints one row per ticker and fiscal year with sales, receivables, days sales in receivables, the DSRI and a status. It also prints which XBRL tag was used for each ticker.

### Run it

```
python expansion/day3_beneish_dsri.py              # the 20 default tickers (takes about 30 seconds)
python expansion/day3_beneish_dsri.py NVDA MSFT    # your own tickers
python expansion/test_day3_dsri.py                 # offline tests
```

### The idea

Receivables are money customers owe for things the company already sold. If a company's receivables grow much faster than its sales, it may be booking sales it has not been paid for. One example is channel stuffing, where extra product is shipped to distributors on long payment terms at quarter end. Slower-paying customers or one big late order look the same, so a high DSRI means "read the filing", not "fraud".

- days sales in receivables = receivables / sales * 365
- DSRI = (receivables this year / sales this year) / (receivables last year / sales last year)

The index compares a company to its own last year because every business has its own normal. A distributor may always wait 60 days to be paid and a grocer 5 days. Only a change from the company's own normal tells you something. The plan's example (sales up 12 percent, receivables up 42 percent) gives about 1.27 and is one of the tests.

Source for the definition: Beneish (1999), "The Detection of Earnings Manipulation", Financial Analysts Journal 55(5).

### Provisional marker

A DSRI above 1.15 shows `PROVISIONAL >1.15`. That is the threshold the plan's Day 5 will alert on. It is a placeholder until Day 5 and no alert text exists yet. Exactly 1.15 is not marked.

Beneish's own average DSRI for manipulators and for other companies is not included here. I could only find those figures on secondary websites and could not open the paper itself, so I left them out rather than quote them unchecked. Add them after reading Table 2 of the paper.

### Which number is which

- Sales is a full-year duration fact (350 to 380 days). Quarterly and 9-month facts are dropped.
- Receivables is a balance sheet snapshot on the last day of the fiscal year (`instant=True` in the Day 1 helper).
- Sales and receivables are matched by exact period end date.

### Tag fallback lists

`SALES_CONCEPTS`, best first: `RevenueFromContractWithCustomerExcludingAssessedTax`, `RevenueFromContractWithCustomerIncludingAssessedTax`, `Revenues`, `SalesRevenueNet`, `RevenuesNetOfInterestExpense` (total revenue for some banks and brokers, Goldman Sachs files only this). `SalesRevenueGoodsNet` is left out because it counts goods only.

`RECEIVABLE_CONCEPTS`, best first: `AccountsReceivableNetCurrent`, `AccountsReceivableNetCurrentAndNoncurrent`, `ReceivablesNetCurrent`, `AccountsNotesAndLoansReceivableNetCurrent`, `AccountsAndNotesReceivableNet`, `AccountsReceivableNet`, `AccountsAndOtherReceivablesNetCurrent`, `PremiumsAndOtherReceivablesNet`.

Rule: use the first tag that has a value for every year shown, so all years share one definition. Example: Pfizer filed `RevenueFromContractWithCustomerExcludingAssessedTax` through 2023 only, and that tag is smaller than total revenue (73.6B against 81.3B for 2021). Pfizer's newest four years are covered by `Revenues`, so that tag is used for all four. If no single tag covers every year, each year takes the first tag that has it and the output says "tag changed between years". Real data does not always make this safe, see the quirks below.

**Sub-line rule (total revenue, not a piece of it).** A tag can cover every year and still be only one line of the income statement. MetLife files `RevenueFromContractWithCustomerExcludingAssessedTax` (about 2.2B to 2.4B, its fee and service contract line) next to `Revenues` (70.99B for 2024, the true total). After the first tag that covers every year is picked, the script compares it with every other tag that also covers every year, using the newest year. If the first tag is under half of the biggest one, it is a piece, and the biggest one is used.

Why not simply "the biggest tag wins". Walmart, Chevron and GM file two total-looking tags a few percent apart (Walmart's `Revenues` includes membership income and is 1 percent larger). A biggest-wins rule would quietly change those companies. The half rule only fires for a real sub-line item. Tags that miss a year cannot win, because every year must share one definition. Insurers do not file a total revenue tag with a different name, they file `Revenues`, so no insurer specific tag was needed.

The year ends come from walking back one year at a time from the newest sales period end (350 to 380 days per step). Old leftover tags (Caterpillar's `SalesRevenueNet` stops in 2017) cannot add years.

### Four years of history for three DSRI values

Each DSRI needs this year and last year, so 4 year-ends give 3 DSRI values. The oldest row always shows `n/a (needs prior year)`. If the SEC data has fewer years or a gap, the script prints a note saying how many DSRI values it could build.

### Statuses

- `ok`: DSRI at or below 1.15.
- `PROVISIONAL >1.15`: see above.
- `(low receivables, noisy)` is added when receivables are under 15 days of sales. The 15 day cutoff is my own rule of thumb, not from the paper. A cash or card seller (Costco is about 4 days) can move its DSRI by 10 percent with a small dollar change. The marker is still shown so nothing is hidden.
- `n/m (financial)`: same SIC code plus size test as Day 2. Banks and insurers do not have receivables in the usual sense, so the DSRI column shows `n/m`. The sales and receivables columns still print so you can see what was found.
- `n/a (no receivables)`, `n/a (no sales)`, `n/a (prior year unusable)`: the data is missing, zero or negative. The script never prints a zero or divides by zero.

### Known quirks

- Notes about numbers that changed between filings. The latest filed number for each year is used (same as Day 1 and Day 2). When it differs from the first filed number by more than 1 percent, a note lists every value filed, with its filing date, for example `values by filing: 56.44B (filed 2023-02-17), then 54.45B (filed 2024-02-14), then 30.00B (filed 2025-02-13)`. The note starts with one of two labels:
  - `restated`: no single step between filings is bigger than 20 percent. That is plausibly the same thing measured again (a correction, a new accounting rule, a small sale of a business). Example: Honeywell's 2023 sales, 36.66B then 33.01B (a 10 percent move, recast after a business moved to discontinued operations).
  - `large unexplained difference`: some step is bigger than 20 percent. The script does not call this a restatement. It could be a different line item filed under the same tag, a different presentation, or a recast after a big business was removed. The script cannot tell which, so open the filings. The 20 percent limit is my own rule of thumb (`SAME_THING_LIMIT`), not from a paper.
  - Example, AIG 2022 revenue goes 56.44B, 54.45B, 30.00B. I opened the FY2024 10-K (filed 2025-02-13). It says Corebridge, the life and retirement business AIG deconsolidated, is shown as discontinued operations for all periods. So the 30.00B is a recast with that business removed, not a correction. The old 56.44B and the new 30.00B describe different perimeters of the company. Sales and receivables for the oldest years can come from different filings, so around a big jump the oldest DSRI can mix two bases. For a financial company the DSRI is not shown anyway.
- Fiscal year labels. Kroger's filings carry inconsistent `fy` values in the SEC data (two different years are labeled 2025). When labels do not go up by exactly one per year, the whole company is labeled by the date rule from Day 1 and a note says so.
- Financial detection is shared with Day 2 (SIC code plus size test). Cisco and Deere are no longer `n/m`. Cisco's financing receivables are small next to its business, and Deere's SIC code is farm machinery. See "Mixed companies" in the Day 2 section for what the numbers include.
- MetLife files `RevenueFromContractWithCustomerExcludingAssessedTax` (2.2B to 2.4B, a small piece) and `Revenues` (the total). The sub-line rule now picks `Revenues`, so MetLife's sales are 70.99B for 2024, which matches the "Total revenues" line of its 2024 10-K. Its receivables tag (`AccountsReceivableNet`, about 0.24B) is still a small line, not premiums receivable. It shows `n/m (financial)` anyway, so only the sales and receivables columns are printed, not a DSRI.
- AIG's sales were already total revenue (`Revenues`, 26.77B for 2025). Only its notes were misleading, see above.
- Lockheed Martin's `ReceivablesNetCurrent` is small because most of what the government owes sits in "contract assets", a separate line. DSRI on receivables alone understates that exposure.
- Deere's sales tag is `Revenues`, which includes finance income, and its trade receivables exclude financing receivables. The same is true for GM and Ford, see the Day 2 section.
