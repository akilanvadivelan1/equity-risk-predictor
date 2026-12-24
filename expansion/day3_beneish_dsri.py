"""
Day 3 of the Risk Radar Expansion Plan: the Days Sales in Receivables Index (DSRI).

The finance idea
    RECEIVABLES are money customers owe the company for things it already sold but has not been paid for yet.
    SALES are what the company says it sold during the year.
    If a company is honest and steady, receivables should grow about as fast as sales.
    If receivables grow MUCH faster than sales, the company may be booking sales it has not collected cash for.
    One way that can happen is "channel stuffing": at the end of a quarter the company ships extra
    product to its distributors on long payment terms, so sales go up now and the cash never shows up.
    It can also just mean the company is giving customers longer to pay, or got a big late order.
    So a high DSRI is a reason to read the filing, not proof of a problem.

The formula (Beneish, 1999, "The Detection of Earnings Manipulation", the DSRI definition)
    days sales in receivables = receivables / sales * 365    (how many days of sales are still unpaid)
    DSRI = (receivables this year / sales this year) / (receivables last year / sales last year)
    Why compare this year to last year: every business has its own normal level. A distributor may always
    wait 60 days for payment and a grocery store 5 days. Only a CHANGE from the company's own normal is a signal.
    DSRI of 1.00 means no change. 1.27 means customers now owe 27 percent more per dollar of sales than last year.

Which kind of number each one is
    Sales is a full-year DURATION number (a total over 12 months).
    Receivables is a balance sheet SNAPSHOT taken on the last day of the fiscal year.
    The Day 1 helpers handle both: annual_values(..., instant=True) is used for receivables.

Four years of history are needed to show three DSRI values
    Each DSRI needs this year AND last year. So 4 year-ends give 3 DSRI values.
    The oldest year is shown in the table, but its DSRI says "n/a (needs prior year)".
    If the SEC data has fewer than 4 years, the script says how many DSRI values it could build.

XBRL names differ between companies
    Sales and receivables are filed under different tag names at different companies, so each metric has an
    ordered list of tags (SALES_CONCEPTS, RECEIVABLE_CONCEPTS). The script uses the first tag in the list
    that covers ALL the years, so every year uses the same definition. If no single tag covers every year
    (the company switched tags), it takes each year from the first tag that has it, and says so.
    The tag used is printed for every ticker.

Default tickers (20 S&P 500 companies, chosen to hit the hard cases)
    Sells mostly for cash or card. Receivables are tiny, so a small dollar change makes DSRI jump around.
    These should look noisy, and they test the "low receivables" note.
      MCD  McDonald's (receivables are mostly rent and royalties from franchisees)
      SBUX Starbucks
      COST Costco (fiscal year ends in late August or early September)
      KR   Kroger (grocer, 52 or 53 week year ending around January 31)
      WMT  Walmart (year ends January 31, uses "fiscal 2026" for the year ending Jan 2026)
      HD   Home Depot (retail, but with a business-customer arm)
    Banks and insurers. Receivables are not meaningful for them (a bank's real "receivables" are its loans),
    so the status should be n/m (financial). Some of them have no receivables tag at all.
      JPM, BAC (banks)   AIG, MET (insurers, with premiums receivable and very different revenue tags)
    Business-to-business companies. They sell to other companies on payment terms, receivables are large,
    and DSRI is the most informative here.
      MSFT, ORCL, CSCO (technology, bills customers)    NVDA (receivables grew very fast with sales)
      CAT, HON (industrial machinery and equipment)     LMT (defense contractor billing the government)
      PFE (drugs sold to wholesalers, also changed which sales tag it files under)
    Odd cases that test the fallback lists.
      CVX  Energy. Files two different receivables tags that differ by several billion dollars.
      DE   Deere. Has a large finance arm, and files its receivables under a different tag than most.

Usage
    python expansion/day3_beneish_dsri.py
    python expansion/day3_beneish_dsri.py NVDA MSFT BAC
"""

import argparse
import sys
import time
from datetime import date

import day1_pull_income_cashflow as d1
import day2_sloan_accruals as d2

DEFAULT_TICKERS = [
    "MCD", "SBUX", "COST", "KR", "WMT", "HD",      # cash or card sellers
    "JPM", "BAC", "AIG", "MET",                    # banks and insurers
    "MSFT", "ORCL", "CSCO", "NVDA", "CAT", "HON", "LMT", "PFE",  # business-to-business
    "CVX", "DE",                                   # odd cases
]

# We need 4 year-ends to get 3 DSRI values (each DSRI compares a year with the year before it).
YEAR_ENDS_NEEDED = 4

# PROVISIONAL marker. The Day 5 alert plan is to alert at DSRI above 1.15. That number is a placeholder
# until it is checked against real data, so the table labels it "provisional" and nothing else uses it.
PROVISIONAL_DSRI_LIMIT = 1.15

# Our own rule of thumb (not from the paper): under this many days of sales in receivables,
# the company is mostly paid at the register, and DSRI swings a lot on small dollar changes.
LOW_RECEIVABLES_DAYS = 15

# Sales tags, best first. The first two are "net sales" under the newer revenue accounting rule (2018 on).
# "Revenues" is the general tag many companies use. SalesRevenueNet is the older name used before 2018.
# SalesRevenueGoodsNet is left out on purpose, it counts goods only and misses services.
SALES_CONCEPTS = [
    "RevenueFromContractWithCustomerExcludingAssessedTax",
    "RevenueFromContractWithCustomerIncludingAssessedTax",
    "Revenues",
    "SalesRevenueNet",
    "RevenuesNetOfInterestExpense",  # total revenue for some banks and brokers (Goldman Sachs files only this)
]

# Receivables tags, best first. "Trade" receivables (money owed for goods and services sold) come first.
RECEIVABLE_CONCEPTS = [
    "AccountsReceivableNetCurrent",
    "AccountsReceivableNetCurrentAndNoncurrent",
    "ReceivablesNetCurrent",
    "AccountsNotesAndLoansReceivableNetCurrent",
    "AccountsAndNotesReceivableNet",
    "AccountsReceivableNet",
    "AccountsAndOtherReceivablesNetCurrent",
    "PremiumsAndOtherReceivablesNet",
]

# SUB-LINE RULE for sales. A tag can cover every year and still be only a small piece of revenue.
# MetLife files RevenueFromContractWithCustomerExcludingAssessedTax (about 2.4B, one fee line) next to
# Revenues (about 77B, the true total). If another tag that also covers every year is more than
# 1 / SUB_LINE_SHARE times bigger (here 2 times), the smaller tag is a piece, so we use the bigger one.
# A plain "biggest tag wins" rule is NOT used, because it would quietly switch ordinary companies
# (Walmart, Chevron, GM) from net sales to a slightly larger total that includes other income.
SUB_LINE_SHARE = 0.5

# Status labels used in the output.
OK = "ok"
PROVISIONAL = "PROVISIONAL >1.15"
NM_FINANCIAL = d2.NM_FINANCIAL
NA_PRIOR = "n/a (needs prior year)"
NA_NO_RECEIVABLES = "n/a (no receivables)"
NA_NO_SALES = "n/a (no sales)"
NA_BAD_PRIOR = "n/a (prior year unusable)"
LOW_NOTE = " (low receivables, noisy)"

# If the latest 10-K shows a number that differs from the first one filed by more than this share,
# we mention it (see change_note).
RESTATEMENT_TOLERANCE = 0.01

# A change up to this size is plausibly the same thing restated (an accounting fix, a small sale of a
# business, a new accounting rule). A bigger jump is more likely a different line item, a different
# presentation, or a business moved to discontinued operations, so we do NOT call it a restatement.
SAME_THING_LIMIT = 0.20


def days_sales_in_receivables(receivables, sales):
    """
    How many days of sales are still unpaid at year end: receivables / sales * 365.
    Returns None (never zero, never an error) if sales is missing or not positive,
    or if receivables is missing or negative.
    """
    if receivables is None or sales is None or sales <= 0 or receivables < 0:
        return None
    return receivables / sales * 365


def dsri(receivables_now, sales_now, receivables_before, sales_before):
    """
    Days Sales in Receivables Index (Beneish, 1999):
        (receivables_t / sales_t) / (receivables_{t-1} / sales_{t-1})

    The top part is this year's receivables per dollar of sales, the bottom part is last year's.
    Above 1 means customers owe more per dollar of sales than a year ago.
    Example from the plan: sales up 12 percent and receivables up 42 percent gives about 1.27.

    Returns None when the answer would be meaningless or impossible:
      - any input is missing
      - sales is zero or negative in either year (cannot divide by it)
      - receivables is zero or negative in either year. Zero would make the answer 0 or divide by zero,
        and it usually means the company does not report receivables at all, not that nobody owes it money.
    """
    values = (receivables_now, sales_now, receivables_before, sales_before)
    if any(v is None for v in values):
        return None
    if sales_now <= 0 or sales_before <= 0 or receivables_now <= 0 or receivables_before <= 0:
        return None
    return (receivables_now / sales_now) / (receivables_before / sales_before)


def dsri_status(index, days_now=None, is_financial=False):
    """
    Turn a DSRI into a status label. Financial companies come first (the index is not meaningful for them).
    Above PROVISIONAL_DSRI_LIMIT gives the provisional marker. A very low days figure adds a "noisy" note.
    """
    if is_financial:
        return NM_FINANCIAL
    if index is None:
        return None
    label = PROVISIONAL if index > PROVISIONAL_DSRI_LIMIT else OK
    if days_now is not None and days_now < LOW_RECEIVABLES_DAYS:
        label += LOW_NOTE
    return label


def year_end_chain(all_ends, count=YEAR_ENDS_NEEDED):
    """
    Start from the newest period end and walk back one year at a time (350 to 380 days earlier,
    so 52 and 53 week years count). Stops early if the data has a gap. Returns the ends oldest first.
    This ignores old leftover tags (like a sales tag the company stopped using in 2017).
    """
    if not all_ends:
        return []
    chain = [max(all_ends)]
    while len(chain) < count:
        this_day = date.fromisoformat(chain[-1])
        earlier = [e for e in all_ends if 350 <= (this_day - date.fromisoformat(e)).days <= 380]
        if not earlier:
            break
        chain.append(max(earlier))
    return sorted(chain)


def build_series(us_gaap, concepts, ends, instant, skip_sub_lines=False):
    """
    Get one value per period end in `ends` (a list of dates), trying the tags in order.
    1. If one tag covers every end, use it. All years then share one definition.
       With skip_sub_lines=True (used for sales) a covering tag is dropped if it is under
       SUB_LINE_SHARE of another covering tag in the newest year, because then it is only a piece of revenue.
    2. Otherwise take each end from the first tag that has it, and report "switched".
    Returns (series, tags_used, switched) where series is {end: fact}. Ends with no data are left out.
    """
    found = {}
    for concept in concepts:
        by_end = d1.annual_values(us_gaap, concept, instant)
        if by_end:
            found[concept] = by_end
    covering = [c for c, by_end in found.items() if all(end in by_end for end in ends)]
    if covering:
        chosen = covering[0]
        if skip_sub_lines:
            newest = ends[-1]
            biggest = max(covering, key=lambda c: found[c][newest]["val"])
            if found[chosen][newest]["val"] < SUB_LINE_SHARE * found[biggest][newest]["val"]:
                chosen = biggest
        return {end: {**found[chosen][end], "concept": chosen} for end in ends}, [chosen], False
    series, used = {}, []
    for end in ends:
        for concept, by_end in found.items():
            if end in by_end:
                series[end] = {**by_end[end], "concept": concept}
                if concept not in used:
                    used.append(concept)
                break
    return series, used, len(used) > 1


def value_history(us_gaap, concept, end, instant):
    """
    Every number the company has filed in a 10-K for this tag and period end, oldest filing first.
    Returns a list of (filed date, value) with repeats of the same value removed.
    """
    entries = us_gaap.get(concept, {}).get("units", {}).get("USD", [])
    same = [f for f in entries if f.get("end") == end and f.get("form") == "10-K" and f.get("fp") == "FY"
            and (instant or d1.is_full_year(f))]
    history = []
    for fact in sorted(same, key=lambda f: f.get("filed", "")):
        if not history or fact["val"] != history[-1][1]:
            history.append((fact.get("filed", ""), fact["val"]))
    return history


def change_note(label, end, history):
    """
    Explain a change in one number between filings, or return None if there is nothing to say.
    Same period end, same tag, but a different number in a later 10-K. Two very different causes look alike:
      - A restatement or small recast: the number moves a little (up to SAME_THING_LIMIT, 20 percent in
        every step). It is plausibly the same thing measured again, so we call it "restated".
      - A big jump (more than 20 percent in some step) is probably NOT a correction. It is more likely a
        different line item, a different presentation, or a business moved to discontinued operations
        (a recast). We label it "large unexplained difference" and do not call it a restatement.
    The filing dates and values are listed so you can open the filings and see which case it is.
    """
    if len(history) < 2:
        return None
    first, latest = history[0][1], history[-1][1]
    if not first or abs(latest - first) / abs(first) <= RESTATEMENT_TOLERANCE:
        return None
    steps = [abs(b[1] - a[1]) / abs(a[1]) if a[1] else 1.0 for a, b in zip(history, history[1:])]
    path = "values by filing: " + ", then ".join(f"{d1.money(v)} (filed {filed})" for filed, v in history)
    if max(steps) <= SAME_THING_LIMIT:
        return f"restated {label} for year ending {end}, {path}. The latest is used."
    return (f"large unexplained difference in {label} for year ending {end}, {path}. "
            f"This is a jump of more than {SAME_THING_LIMIT * 100:.0f}% in one step, so it may be a different "
            f"line item, a different presentation or a business recast as discontinued, not a plain "
            f"restatement. The latest is used, and the DSRI near this year may compare different bases.")


def analyze_company(companyfacts, sic=None):
    """
    Build the DSRI rows for one company. No network access here.
    Returns a dict with the entity name, rows (oldest first), the tags used, and plain-English notes.
    """
    us_gaap = companyfacts.get("facts", {}).get("us-gaap", {})
    reason = d2.financial_reason(companyfacts, sic)
    financial = reason is not None

    # Find the year ends from the sales data, then look up sales and receivables for exactly those dates.
    sales_ends = set()
    for concept in SALES_CONCEPTS:
        sales_ends |= set(d1.annual_values(us_gaap, concept))
    ends = year_end_chain(sorted(sales_ends))
    sales, sales_tags, sales_switched = build_series(us_gaap, SALES_CONCEPTS, ends, instant=False,
                                                     skip_sub_lines=True)
    recs, rec_tags, rec_switched = build_series(us_gaap, RECEIVABLE_CONCEPTS, ends, instant=True)

    notes = []
    if reason:
        notes.append(f"treated as financial because {reason}, so the DSRI is not shown")
    if not ends:
        notes.append("no annual sales found under any known tag")
    elif len(ends) < YEAR_ENDS_NEEDED:
        notes.append(f"only {len(ends)} years of sales history found, so at most {max(len(ends) - 1, 0)} DSRI values "
                     f"(4 year-ends are needed for 3)")
    if ends and not recs:
        notes.append("no usable receivables found under any known tag")
    if sales_switched:
        notes.append("sales tag changed between years, definitions may differ: " + ", ".join(sales_tags))
    if rec_switched:
        notes.append("receivables tag changed between years, definitions may differ: " + ", ".join(rec_tags))
    missing = [e for e in ends if e not in recs]
    if recs and missing:
        notes.append("no receivables value for year end(s): " + ", ".join(missing))

    # Fiscal year labels come from the company's own filings (see Day 1). A few companies mislabel their
    # filings, so two years get the same label (Kroger does this). If the labels do not go up by exactly
    # one per year, we fall back to the date rule for the whole company so the table is not confusing.
    labels = [(sales.get(e) or {}).get("label_fy") for e in ends]
    labels_ok = all(labels) and all(b - a == 1 for a, b in zip(labels, labels[1:]))
    if not labels_ok and len(ends) > 1:
        notes.append("the company's own fiscal year labels in the SEC data are inconsistent, "
                     "so labels come from the period end date instead")

    rows = []
    for i, end in enumerate(ends):
        sale_fact, rec_fact = sales.get(end), recs.get(end)
        sale = sale_fact["val"] if sale_fact else None
        rec = rec_fact["val"] if rec_fact else None
        fy = labels[i] if labels_ok else d1.fiscal_year_from_end_date(end)
        days = days_sales_in_receivables(rec, sale)
        row = {"fiscal_year": fy, "period_end": end, "sales": sale, "receivables": rec,
               "days": days, "dsri": None, "status": None}
        prev = rows[i - 1] if i > 0 else None
        if financial:
            row["status"] = NM_FINANCIAL
        elif sale is None or sale <= 0:
            row["status"] = NA_NO_SALES
        elif rec is None or rec <= 0:
            row["status"] = NA_NO_RECEIVABLES
        elif prev is None:
            row["status"] = NA_PRIOR
        else:
            row["dsri"] = dsri(rec, sale, prev["receivables"], prev["sales"])
            row["status"] = dsri_status(row["dsri"], days) or NA_BAD_PRIOR
        rows.append(row)

    # Check whether the numbers we actually used changed between filings.
    for end in ends:
        for label, fact, concepts_instant in (("sales", sales.get(end), False),
                                              ("receivables", recs.get(end), True)):
            if not fact:
                continue
            tag = fact["concept"]
            note = change_note(label, end, value_history(us_gaap, tag, end, concepts_instant))
            if note:
                notes.append(note)
    return {"entity": companyfacts.get("entityName"), "is_financial": financial, "financial_reason": reason,
            "rows": rows, "sales_tags": sales_tags, "receivable_tags": rec_tags, "notes": notes}


def fmt_dsri(row):
    if row["status"] == NM_FINANCIAL:
        return "n/m"
    return "n/a" if row["dsri"] is None else f"{row['dsri']:.2f}"


def fmt_days(row):
    return "n/a" if row["days"] is None else f"{row['days']:.1f}"


def print_table(results):
    print(f"\n{'Ticker':<7}{'FY':<6}{'Period end':<12}{'Sales':>11}{'Receivables':>13}"
          f"{'Days sales':>12}{'DSRI':>7}  Status")
    print("-" * 100)
    for ticker, info in results.items():
        if "error" in info:
            print(f"{ticker:<7}ERROR: {info['error']}")
            continue
        if not info["rows"]:
            print(f"{ticker:<7}NOTE: no annual data found ({info['entity']})")
        for r in info["rows"]:
            print(f"{ticker:<7}{r['fiscal_year']:<6}{r['period_end']:<12}{d1.money(r['sales']):>11}"
                  f"{d1.money(r['receivables']):>13}{fmt_days(r):>12}{fmt_dsri(r):>7}  {r['status']}")
        for note in info.get("notes", []):
            print(f"{ticker:<7}NOTE: {note}")
    print("\nTags used (sales | receivables):")
    for ticker, info in results.items():
        if "rows" in info:
            print(f"  {ticker}: {', '.join(info['sales_tags']) or 'none'} | {', '.join(info['receivable_tags']) or 'none'}")
    print(f"\nDays sales = receivables / sales * 365. DSRI = (receivables / sales) this year divided by the same last year.")
    print(f"{PROVISIONAL} is a PROVISIONAL marker for DSRI above {PROVISIONAL_DSRI_LIMIT}. "
          f"It is a placeholder until Day 5, not a verdict.")
    print(f"'low receivables, noisy' means under {LOW_RECEIVABLES_DAYS} days of sales unpaid, so DSRI swings on small dollar changes.")
    print(f"{NM_FINANCIAL}: banks and insurers do not have receivables in the usual sense, so the index is not shown.")
    print("Each DSRI needs the year before it, so 4 year-ends give 3 DSRI values. The oldest year always shows n/a.")


def main():
    parser = argparse.ArgumentParser(description="Days Sales in Receivables Index (Beneish 1999) from SEC XBRL.")
    parser.add_argument("tickers", nargs="*", help="tickers to check (default: 20 mixed-industry S&P 500 names)")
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
            results[ticker] = analyze_company(facts, sic=d2.fetch_sic(cik))
        except Exception as e:
            results[ticker] = {"error": f"download failed ({e})"}

    print_table(results)
    return 0


if __name__ == "__main__":
    sys.exit(main())
