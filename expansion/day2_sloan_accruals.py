"""
Day 2 of the Risk Radar Expansion Plan: the Sloan accrual ratio and the cash-versus-profit flag.

The finance idea
    A company's net income is an accounting opinion. It counts a sale when the sale is made,
    even if the customer has not paid yet. Operating cash flow is the money that actually came in.
    The gap between the two (net income minus operating cash flow) is called ACCRUALS.
    Big positive accruals mean profit is not turning into cash. Sloan (1996) showed that
    companies with high accruals tend to see their profits fade later, so it is a warning sign.

What this script computes for each ticker and fiscal year
    accruals            = net income - operating cash flow
    average total assets = (assets at the end of this year + assets at the end of last year) / 2
    Sloan accrual ratio = accruals / average total assets
    80 percent flag     = operating cash flow is below 80 percent of net income

Why we need 4 years of total assets to show 3 years of ratios
    Averaging needs last year's assets too. So for 3 years of ratios we pull 4 year-ends of
    the Assets tag. The oldest year only supplies the "last year" number.
    If a year has no prior year-end assets in the SEC data, its ratio shows "n/a".

Usage
    python expansion/day2_sloan_accruals.py
    python expansion/day2_sloan_accruals.py TGT MSFT BAC
"""

import argparse
import sys
import time
from datetime import date

import day1_pull_income_cashflow as d1

DEFAULT_TICKERS = d1.DEFAULT_TICKERS
YEARS = d1.YEARS

# The flag rule: warn when cash from operations is below this share of net income.
CASH_TO_PROFIT_LIMIT = 0.80

# Total assets is a balance sheet number (a snapshot on the last day of the year).
ASSET_CONCEPTS = {"total_assets": ["Assets"]}

# Banks, insurers and brokers: how we recognize them.
# Their cash flow statement does not mean what it means for a store or a factory.
# A bank's loans and deposits run through operating cash flow, so the cash number swings by
# hundreds of billions for reasons that have nothing to do with how good the profit is.
#
# The rule is "banking, insurance or brokerage is the MAIN business". Having a finance arm is not enough.
# Cisco rents and finances its own equipment, and Deere, GM, Ford and Caterpillar have captive finance
# companies that lend to their own customers. Those are factories first, so they are NOT financial here.
# We do not keep a list of company names. Two general tests are used, and either one is enough:
#   1. The SIC code (the SEC's industry number for the company). 6000 to 6499 means banks, credit
#      companies, brokers, exchanges and insurers. It describes the main business, so it is the first test.
#   2. A size test on the numbers, used when the SIC code is missing or odd. A bank is mostly deposits
#      and an insurer is mostly premiums, so we ask how BIG those are compared with the whole company.
#      A single tag existing is not enough, because a leasing business also files loan style tags.
FINANCIAL_SIC_FIRST = 6000
FINANCIAL_SIC_LAST = 6499

DEPOSITS_TAG = "Deposits"                    # money customers keep at a bank
PREMIUMS_TAG = "PremiumsEarnedNet"           # insurance premiums earned
REVENUE_TAGS = ["Revenues", "RevenuesNetOfInterestExpense"]  # total revenue, used as the yardstick

# Share of total assets that must be deposits (real banks are about 30 to 75 percent).
DEPOSITS_SHARE_OF_ASSETS = 0.25
# Share of total revenue that must be insurance premiums (Deere's tiny insurance line is under 1 percent).
PREMIUMS_SHARE_OF_REVENUE = 0.25
# A tag only counts if it has a value for a recent year. Some tags were dropped years ago.
RECENT_DAYS = 400

# Status labels used in the output.
FLAG = "FLAG"
OK = "ok"
NM_LOSS = "n/m (loss)"
NM_FINANCIAL = "n/m (financial)"

STATUS_NOTES = {
    NM_LOSS: "net income is zero or negative, so a percentage of it means nothing. "
             "Not flagged by the 80 percent rule.",
    NM_FINANCIAL: "banks, insurers and brokers move customer money through operating cash flow, "
                  "so cash below profit is normal for them and not a warning. Not flagged.",
}


def latest_value(us_gaap, tag, newest_end, instant):
    """
    The newest annual value for a tag, but only if it is recent (within RECENT_DAYS of `newest_end`,
    the company's latest balance sheet date). Returns None for a missing or stale tag.
    """
    found = d1.annual_values(us_gaap, tag, instant)
    if not found or not newest_end:
        return None
    end = max(found)
    if (date.fromisoformat(newest_end) - date.fromisoformat(end)).days > RECENT_DAYS:
        return None
    return found[end]["val"]


def financial_reason(companyfacts, sic=None):
    """
    Say WHY a company counts as financial, or return None if it does not.
    `sic` is the SEC industry code as a number (or None if we could not get it).
    Test 1 is the SIC code. Test 2 is the size of deposits and premiums (see the notes above).
    """
    if sic is not None and FINANCIAL_SIC_FIRST <= sic <= FINANCIAL_SIC_LAST:
        return f"SIC code {sic} (bank, broker or insurer)"

    us_gaap = companyfacts.get("facts", {}).get("us-gaap", {})
    assets_found = d1.annual_values(us_gaap, "Assets", instant=True)
    if not assets_found:
        return None
    newest_end = max(assets_found)
    assets = assets_found[newest_end]["val"]

    deposits = latest_value(us_gaap, DEPOSITS_TAG, newest_end, instant=True)
    if deposits and assets > 0 and deposits / assets >= DEPOSITS_SHARE_OF_ASSETS:
        return f"deposits are {deposits / assets * 100:.0f}% of total assets"

    premiums = latest_value(us_gaap, PREMIUMS_TAG, newest_end, instant=False)
    for tag in REVENUE_TAGS:
        revenue = latest_value(us_gaap, tag, newest_end, instant=False)
        if revenue and revenue > 0:
            if premiums and premiums / revenue >= PREMIUMS_SHARE_OF_REVENUE:
                return f"insurance premiums are {premiums / revenue * 100:.0f}% of revenue"
            break
    return None


def is_financial_company(companyfacts, sic=None):
    """True if banking, insurance or brokerage is the company's main business."""
    return financial_reason(companyfacts, sic) is not None


def fetch_sic(cik):
    """
    Ask the SEC for the company's SIC code (its industry number). Returns an int, or None if the
    download fails or the code is missing. A failure is not fatal, the size test still runs.
    """
    try:
        data = d1.fetch_json(f"https://data.sec.gov/submissions/CIK{cik}.json")
        return int(data.get("sic"))
    except Exception:
        return None


def sloan_accrual_ratio(net_income, operating_cash_flow, assets_end, assets_start):
    """
    Sloan accrual ratio = (net income - operating cash flow) / average total assets.

    Accruals are the part of profit that is NOT backed by cash. Dividing by average assets
    scales it by the size of the company, so a small and a large company can be compared.
    This follows the "Variable Measurement" section of Sloan (1996), which scales by
    average total assets. Returns None if an input is missing or the average is not positive.

    Why the cash flow method and not Sloan's balance sheet method:
    Sloan (1996) built accruals from changes in balance sheet items (current assets, cash,
    current liabilities, debt due soon, taxes payable, and depreciation). That needs about
    six extra tags that companies fill in differently. The cash flow method (net income minus
    operating cash flow) needs two tags that every company reports. The two give nearly the
    same answer, except when a company buys or sells businesses, which moves balance sheet
    items without being an accrual. Later researchers (Hribar and Collins, 2002) showed the
    cash flow method is the cleaner measure for that reason.
    """
    if None in (net_income, operating_cash_flow, assets_end, assets_start):
        return None
    average_assets = (assets_end + assets_start) / 2
    if average_assets <= 0:
        return None
    return (net_income - operating_cash_flow) / average_assets


def cash_below_profit_flag(net_income, operating_cash_flow, is_financial=False):
    """
    Decide the status of one company-year. Returns FLAG, OK, NM_LOSS or NM_FINANCIAL.

    Rule: FLAG when operating cash flow is below 80 percent of net income.
    We test operating_cash_flow < 0.80 * net_income, which avoids dividing by net income.

    Two cases where the rule is not meaningful (n/m), and why:
    1. Financial company. See the financial company notes above. Checked first.
    2. Net income of zero or less. "Cash is 80 percent of a loss" makes no sense. With a loss of
       -100 and cash flow of -90, the test -90 < -80 would call it a flag, while the company
       actually burned LESS cash than it lost. A loss is a different warning sign, and
       the loss itself is already visible in the table, so we do not call it a flag here.
    Missing data returns None.
    """
    if net_income is None or operating_cash_flow is None:
        return None
    if is_financial:
        return NM_FINANCIAL
    if net_income <= 0:
        return NM_LOSS
    return FLAG if operating_cash_flow < CASH_TO_PROFIT_LIMIT * net_income else OK


def prior_year_end(end, assets_by_end):
    """
    Find last year's total assets for a period ending on `end`.
    We want the year-end 350 to 380 days earlier (a 52 or 53 week year is 364 or 371 days).
    Returns None if the SEC data has a gap there, instead of wrongly using an older year.
    """
    this_day = date.fromisoformat(end)
    for other, value in assets_by_end.items():
        gap = (this_day - date.fromisoformat(other)).days
        if 350 <= gap <= 380:
            return value
    return None


def analyze_company(companyfacts, years=YEARS, sic=None):
    """
    Build one row per fiscal year for a company. No network access here.
    Uses the Day 1 extraction for net income and operating cash flow, plus one more year
    of total assets than we show, so the oldest shown year still has a "last year" to average with.
    """
    base = d1.extract_company(companyfacts, years)
    assets = d1.extract_company(companyfacts, years + 1, ASSET_CONCEPTS, instant=True)
    reason = financial_reason(companyfacts, sic)
    financial = reason is not None

    ni = {y["period_end"]: y for y in base["metrics"]["net_income"]["years"]}
    cf = {y["period_end"]: y for y in base["metrics"]["operating_cash_flow"]["years"]}
    assets_by_end = {y["period_end"]: y["value_usd"] for y in assets["metrics"]["total_assets"]["years"]}

    rows = []
    for end in sorted(set(ni) | set(cf)):
        net_income = ni[end]["value_usd"] if end in ni else None
        ocf = cf[end]["value_usd"] if end in cf else None
        assets_end = assets_by_end.get(end)
        assets_start = prior_year_end(end, assets_by_end)
        rows.append({
            "fiscal_year": (ni.get(end) or cf.get(end))["fiscal_year"],
            "period_end": end,
            "net_income": net_income,
            "operating_cash_flow": ocf,
            "assets_end": assets_end,
            "assets_start": assets_start,
            "accruals": None if None in (net_income, ocf) else net_income - ocf,
            "ratio": sloan_accrual_ratio(net_income, ocf, assets_end, assets_start),
            "cash_to_profit": ocf / net_income if None not in (net_income, ocf) and net_income > 0 else None,
            "status": cash_below_profit_flag(net_income, ocf, financial),
        })
    return {"entity": base["entity"], "is_financial": financial,
            "financial_reason": reason, "rows": rows}


def pct(value):
    return "n/a" if value is None else f"{value * 100:.0f}%"


def print_table(results):
    print(f"\n{'Ticker':<7}{'FY':<6}{'Net income':>12}{'Op. cash flow':>15}{'Assets start':>14}"
          f"{'Assets end':>12}{'Accruals':>11}{'Sloan ratio':>13}{'Cash/NI':>9}  Status")
    print("-" * 114)
    notes = set()
    for ticker, info in results.items():
        if "error" in info:
            print(f"{ticker:<7}ERROR: {info['error']}")
            continue
        if not info["rows"]:
            print(f"{ticker:<7}NOTE: no annual data found ({info['entity']})")
        for r in info["rows"]:
            ratio = "n/a" if r["ratio"] is None else f"{r['ratio'] * 100:.1f}%"
            status = r["status"] or "n/a (missing data)"
            if r["status"] == NM_FINANCIAL:
                ratio = "n/m"  # the ratio is still stored in the data, but we do not show it as a signal
            if r["status"] in STATUS_NOTES:
                notes.add(r["status"])
            print(f"{ticker:<7}{r['fiscal_year']:<6}{d1.money(r['net_income']):>12}"
                  f"{d1.money(r['operating_cash_flow']):>15}{d1.money(r['assets_start']):>14}"
                  f"{d1.money(r['assets_end']):>12}{d1.money(r['accruals']):>11}{ratio:>13}"
                  f"{pct(r['cash_to_profit']):>9}  {status}")
    print(f"\nFLAG means operating cash flow is below {CASH_TO_PROFIT_LIMIT * 100:.0f}% of net income.")
    print("Sloan ratio = (net income - operating cash flow) / average of start and end total assets.")
    for status in sorted(notes):
        print(f"{status}: {STATUS_NOTES[status]}")
    for ticker, info in results.items():
        if info.get("financial_reason"):
            print(f"  {ticker} is treated as financial because {info['financial_reason']}.")


def main():
    parser = argparse.ArgumentParser(description="Sloan accrual ratio and cash-below-profit flag from SEC XBRL.")
    parser.add_argument("tickers", nargs="*", help="tickers to check (default: same as Day 1)")
    args = parser.parse_args()
    tickers = [t.upper().replace(".", "-") for t in (args.tickers or DEFAULT_TICKERS)]

    try:
        cik_map = d1.load_cik_map()
    except Exception as e:
        print(f"Could not download the SEC ticker list: {e}")
        return 1

    results = {}
    for ticker in tickers:
        cik = cik_map.get(ticker)
        if not cik:
            results[ticker] = {"error": "ticker not found in SEC list"}
            continue
        time.sleep(d1.PAUSE_SECONDS)  # be polite to the SEC servers
        try:
            facts = d1.fetch_json(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json")
            time.sleep(d1.PAUSE_SECONDS)
            results[ticker] = analyze_company(facts, sic=fetch_sic(cik))
        except Exception as e:
            results[ticker] = {"error": f"download failed ({e})"}

    print_table(results)
    return 0


if __name__ == "__main__":
    sys.exit(main())
