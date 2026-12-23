"""
Day 1 of the Risk Radar Expansion Plan: pull net income and operating cash flow.

What it does
    For each ticker, ask the SEC for its XBRL "companyfacts" file and pull two numbers
    for the 3 most recent fiscal years:
      - NetIncomeLoss (profit after everything, from the income statement)
      - NetCashProvidedByUsedInOperatingActivities (cash from operations, from the cash flow statement)
    Then print a table and save the raw result to a JSON file.
    This script does NOT compute any ratios or flags. That is Day 2.

Default tickers (5 S&P 500 companies from different industries)
    AAPL  Technology hardware (fiscal year ends in September, not December)
    JPM   Banking (banks have unusual cash flow, a good stress test for later checks)
    CVX   Energy (heavy assets, profits swing with oil prices)
    JNJ   Health care (steady, large, calendar fiscal year)
    WMT   Retail (fiscal year ends January 31, another non-calendar year)
    Picking different industries means the Day 2 checks see very different accounting shapes.

Usage
    python expansion/day1_pull_income_cashflow.py
    python expansion/day1_pull_income_cashflow.py TGT MSFT --out my_result.json
"""

import argparse
import json
import sys
import time
import urllib.request
from datetime import date

# Same User-Agent style as SEC_HEADERS in app.py. The SEC requires a User-Agent that identifies you.
SEC_HEADERS = {
    "User-Agent": "ERPSA Research Tool admin@example.com",
    "Accept": "application/json",
}

DEFAULT_TICKERS = ["AAPL", "JPM", "CVX", "JNJ", "WMT"]
YEARS = 3

# Companies do not all use the same XBRL tag. We try the main tag first, then fall back in order.
CONCEPTS = {
    "net_income": [
        "NetIncomeLoss",
        "ProfitLoss",  # includes the share owned by minority holders, used when NetIncomeLoss is absent
        "NetIncomeLossAvailableToCommonStockholdersBasic",
    ],
    "operating_cash_flow": [
        "NetCashProvidedByUsedInOperatingActivities",
        "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations",
    ],
}

# The SEC asks for at most 10 requests per second. We wait much longer than that between calls.
PAUSE_SECONDS = 1.0


def fetch_json(url):
    """Download a URL and parse it as JSON. Raises an error if the request fails."""
    req = urllib.request.Request(url, headers=SEC_HEADERS)
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode())


def load_cik_map():
    """One request gives us the ticker -> CIK table for every listed company."""
    data = fetch_json("https://www.sec.gov/files/company_tickers.json")
    return {str(e["ticker"]).upper(): str(e["cik_str"]).zfill(10) for e in data.values()}


def fiscal_year_from_end_date(end):
    """
    Turn a period end date like '2025-02-01' into a fiscal year number.
    We use the period END date, never the filing date, because a 10-K is filed
    weeks after the year closes (sometimes in the next calendar year).
    Retailers end their year in late January or the first days of February (52/53 week years).
    This is only the FALLBACK rule, used when the SEC data has no fiscal year label of its own
    (see annual_values). It names those years after the year they mostly cover,
    so a year ending 2025-02-01 is "fiscal 2024". That matches Target and Home Depot,
    but not Walmart or Nvidia, which name the year after the calendar year it ends in.
    No date rule can get all of them right, which is why we prefer the company's own label.
    """
    d = date.fromisoformat(end)
    if d.month == 1 or (d.month == 2 and d.day <= 7):
        return d.year - 1
    return d.year


def is_full_year(fact):
    """
    True only for a full-year duration. Facts also include 3, 6 and 9 month periods,
    which we must not mix in. A fiscal year is 364 to 371 days for 52/53 week companies
    and about 365 for everyone else, so we accept 350 to 380 days.
    """
    start, end = fact.get("start"), fact.get("end")
    if not start or not end:
        return False
    days = (date.fromisoformat(end) - date.fromisoformat(start)).days
    return 350 <= days <= 380


def annual_values(us_gaap, concept, instant=False):
    """
    Return {period_end_date: fact} for one concept using only annual 10-K numbers.
    - form must be 10-K and fp must be FY (the SEC's tag for a full-year report).
    - the duration check removes cumulative or partial-year numbers.
      Balance sheet items (like total assets) are a snapshot on one day and have no start date,
      so for those pass instant=True and the duration check is skipped.
    - each kept fact gets a "label_fy" key, the fiscal year the COMPANY calls that period.
      Every 10-K carries an "fy" field naming its own fiscal year, but older years also appear
      as comparison columns in later 10-Ks, and those copies carry the later report's fy.
      The earliest filed 10-K that contains a period end is the report about that year,
      so its fy is the company's own name for the year (Walmart: year ending 2025-01-31 is 2025).
    - the same year shows up again in later 10-Ks (as a comparison column, sometimes restated).
      We group by period end date and keep the fact with the latest 'filed' date,
      which is the company's most recent version of that number.
    """
    entries = us_gaap.get(concept, {}).get("units", {}).get("USD", [])
    best = {}
    first_seen = {}  # period end -> (filed date, fy) of the earliest 10-K that reports it
    for fact in entries:
        if fact.get("form") != "10-K" or fact.get("fp") != "FY":
            continue
        if not instant and not is_full_year(fact):
            continue
        end = fact["end"]
        filed = fact.get("filed", "")
        if end not in best or filed > best[end].get("filed", ""):
            best[end] = fact
        if fact.get("fy") and (end not in first_seen or filed < first_seen[end][0]):
            first_seen[end] = (filed, fact["fy"])
    return {end: {**fact, "label_fy": first_seen[end][1] if end in first_seen else None}
            for end, fact in best.items()}


def latest_years(us_gaap, concepts, years=YEARS, instant=False):
    """
    Try each tag name in order and use the first one that has annual data.
    Returns (tag_used, {period_end: fact}) for the newest `years` years.
    If no tag has data, returns (None, {}), so the caller can say the data is missing.
    """
    for concept in concepts:
        found = annual_values(us_gaap, concept, instant)
        if found:
            newest = sorted(found)[-years:]
            return concept, {end: found[end] for end in newest}
    return None, {}


def extract_company(companyfacts, years=YEARS, concepts=CONCEPTS, instant=False):
    """
    Pull metrics out of one companyfacts document. No network access here.
    Day 2 reuses this with its own `concepts` (and instant=True for balance sheet items).
    """
    us_gaap = companyfacts.get("facts", {}).get("us-gaap", {})
    result = {"entity": companyfacts.get("entityName"), "metrics": {}}
    for name, tags in concepts.items():
        tag, found = latest_years(us_gaap, tags, years, instant)
        result["metrics"][name] = {
            "tag": tag,
            "years": [
                {
                    "fiscal_year": fact.get("label_fy") or fiscal_year_from_end_date(end),
                    "period_end": end,
                    "value_usd": fact["val"],  # keeps its sign, a loss stays negative
                    "filed": fact.get("filed"),
                    "accession": fact.get("accn"),
                }
                for end, fact in sorted(found.items())
            ],
        }
    return result


def money(value):
    """Show dollars in billions (or millions for small numbers) and keep the minus sign."""
    if value is None:
        return "n/a"
    if abs(value) >= 1e9:
        return f"{value / 1e9:,.2f}B"
    return f"{value / 1e6:,.0f}M"


def print_table(results):
    print(f"\n{'Ticker':<7}{'FY':<6}{'Period end':<12}{'Net income (USD)':>18}{'Operating CF (USD)':>22}")
    print("-" * 65)
    for ticker, info in results.items():
        if "error" in info:
            print(f"{ticker:<7}ERROR: {info['error']}")
            continue
        ni = {y["period_end"]: y for y in info["metrics"]["net_income"]["years"]}
        cf = {y["period_end"]: y for y in info["metrics"]["operating_cash_flow"]["years"]}
        ends = sorted(set(ni) | set(cf))
        for end in ends:
            fy = (ni.get(end) or cf.get(end))["fiscal_year"]
            ni_text = money(ni[end]["value_usd"]) if end in ni else "MISSING"
            cf_text = money(cf[end]["value_usd"]) if end in cf else "MISSING"
            print(f"{ticker:<7}{fy:<6}{end:<12}{ni_text:>18}{cf_text:>22}")
        for name, label in (("net_income", "net income"), ("operating_cash_flow", "operating cash flow")):
            if not info["metrics"][name]["years"]:
                print(f"{ticker:<7}NOTE: no annual {label} found under any known tag ({info['entity']})")
    print("\nTags used:")
    for ticker, info in results.items():
        if "metrics" in info:
            print(f"  {ticker}: {info['metrics']['net_income']['tag']}, "
                  f"{info['metrics']['operating_cash_flow']['tag']}")


def main():
    parser = argparse.ArgumentParser(description="Pull net income and operating cash flow from SEC XBRL.")
    parser.add_argument("tickers", nargs="*", help="tickers to pull (default: 5 mixed-industry S&P 500 names)")
    parser.add_argument("--out", default="expansion/day1_output.json", help="where to write the raw JSON")
    args = parser.parse_args()
    tickers = [t.upper().replace(".", "-") for t in (args.tickers or DEFAULT_TICKERS)]

    try:
        cik_map = load_cik_map()
    except Exception as e:
        print(f"Could not download the SEC ticker list: {e}")
        return 1

    results = {}
    for ticker in tickers:
        cik = cik_map.get(ticker)
        if not cik:
            results[ticker] = {"error": "ticker not found in SEC list"}
            continue
        time.sleep(PAUSE_SECONDS)  # be polite to the SEC servers
        try:
            facts = fetch_json(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json")
            results[ticker] = {"cik": cik, **extract_company(facts)}
        except Exception as e:
            results[ticker] = {"error": f"download failed ({e})"}

    print_table(results)
    with open(args.out, "w") as f:
        json.dump(results, f, indent=2)
    print(f"\nRaw result written to {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
