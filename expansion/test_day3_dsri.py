"""Offline tests for Day 3. Uses small made-up companyfacts samples, no network."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(__file__))
import day3_beneish_dsri as d3


def flow(start, end, val, fy, filed):
    return {"start": start, "end": end, "val": val, "form": "10-K", "fp": "FY", "filed": filed, "fy": fy, "accn": "x"}


def snap(end, val, fy, filed):
    return {"end": end, "val": val, "form": "10-K", "fp": "FY", "filed": filed, "fy": fy, "accn": "x"}


def company(extra):
    """Build a companyfacts document. `extra` maps tag name to a list of facts."""
    return {"entityName": "Sample", "facts": {"us-gaap": {k: {"units": {"USD": v}} for k, v in extra.items()}}}


def sales_facts(values, start_year=2021):
    """One calendar-year sales fact per value, filed the March after year end."""
    return [flow(f"{y}-01-01", f"{y}-12-31", v, y, f"{y + 1}-03-01") for y, v in enumerate(values, start_year)]


def receivable_facts(values, start_year=2021):
    return [snap(f"{y}-12-31", v, y, f"{y + 1}-03-01") for y, v in enumerate(values, start_year)]


SALES = "RevenueFromContractWithCustomerExcludingAssessedTax"
AR = "AccountsReceivableNetCurrent"


class Formula(unittest.TestCase):
    def test_plan_example(self):
        # Sales up 12 percent, receivables up 42 percent: (14.2 / 112) / (10 / 100) = 1.268
        self.assertAlmostEqual(d3.dsri(14.2, 112, 10, 100), 1.2679, places=3)
        self.assertEqual(round(d3.dsri(14.2, 112, 10, 100), 2), 1.27)

    def test_no_change_is_one(self):
        self.assertAlmostEqual(d3.dsri(20, 200, 10, 100), 1.0)

    def test_receivables_shrinking_gives_below_one(self):
        self.assertLess(d3.dsri(8, 100, 10, 100), 1.0)

    def test_hand_worked_numbers(self):
        # last year 40 / 400 = 0.10, this year 66 / 440 = 0.15, so DSRI = 1.5
        self.assertAlmostEqual(d3.dsri(66, 440, 40, 400), 1.5)

    def test_days_sales(self):
        # 50 owed on 365 of sales is exactly 50 days
        self.assertAlmostEqual(d3.days_sales_in_receivables(50, 365), 50.0)


class EdgeCases(unittest.TestCase):
    def test_missing_input_gives_none(self):
        self.assertIsNone(d3.dsri(None, 100, 10, 100))
        self.assertIsNone(d3.dsri(10, 100, 10, None))

    def test_zero_or_negative_sales_gives_none(self):
        self.assertIsNone(d3.dsri(10, 0, 10, 100))
        self.assertIsNone(d3.dsri(10, 100, 10, 0))
        self.assertIsNone(d3.dsri(10, -5, 10, 100))
        self.assertIsNone(d3.days_sales_in_receivables(10, 0))

    def test_zero_or_negative_receivables_gives_none_not_zero(self):
        self.assertIsNone(d3.dsri(0, 100, 10, 100))
        self.assertIsNone(d3.dsri(10, 100, 0, 100))
        self.assertIsNone(d3.dsri(-1, 100, 10, 100))

    def test_zero_receivables_days_is_zero_but_missing_is_none(self):
        self.assertEqual(d3.days_sales_in_receivables(0, 100), 0.0)
        self.assertIsNone(d3.days_sales_in_receivables(None, 100))


class Flag(unittest.TestCase):
    def test_above_limit_is_provisional(self):
        self.assertEqual(d3.dsri_status(1.16, days_now=60), d3.PROVISIONAL)

    def test_exactly_at_limit_is_not_flagged(self):
        self.assertEqual(d3.dsri_status(1.15, days_now=60), d3.OK)

    def test_below_limit_is_ok(self):
        self.assertEqual(d3.dsri_status(0.9, days_now=60), d3.OK)

    def test_low_receivables_adds_noisy_note_and_keeps_flag(self):
        self.assertEqual(d3.dsri_status(1.4, days_now=5), d3.PROVISIONAL + d3.LOW_NOTE)
        self.assertEqual(d3.dsri_status(1.0, days_now=5), d3.OK + d3.LOW_NOTE)

    def test_financial_company_is_not_meaningful(self):
        self.assertEqual(d3.dsri_status(2.0, days_now=60, is_financial=True), d3.NM_FINANCIAL)

    def test_no_index_gives_no_status(self):
        self.assertIsNone(d3.dsri_status(None))


class Company(unittest.TestCase):
    def test_four_years_give_three_dsri_values(self):
        facts = company({SALES: sales_facts([100, 112, 120, 130]), AR: receivable_facts([10, 14.2, 15, 16])})
        rows = d3.analyze_company(facts)["rows"]
        self.assertEqual(len(rows), 4)
        self.assertEqual(rows[0]["status"], d3.NA_PRIOR)
        self.assertIsNone(rows[0]["dsri"])
        self.assertEqual(round(rows[1]["dsri"], 2), 1.27)
        self.assertEqual(rows[1]["status"], d3.PROVISIONAL)
        self.assertEqual(sum(r["dsri"] is not None for r in rows), 3)

    def test_two_years_only_says_so(self):
        facts = company({SALES: sales_facts([100, 112]), AR: receivable_facts([10, 14.2])})
        result = d3.analyze_company(facts)
        self.assertEqual(sum(r["dsri"] is not None for r in result["rows"]), 1)
        self.assertTrue(any("only 2 years" in n for n in result["notes"]))

    def test_no_receivables_is_reported_not_crashed(self):
        result = d3.analyze_company(company({SALES: sales_facts([100, 112, 120, 130])}))
        self.assertTrue(all(r["status"] == d3.NA_NO_RECEIVABLES for r in result["rows"]))
        self.assertTrue(all(r["dsri"] is None and r["receivables"] is None for r in result["rows"]))
        self.assertTrue(any("no usable receivables" in n for n in result["notes"]))

    def test_zero_receivables_is_not_used(self):
        facts = company({SALES: sales_facts([100, 112, 120, 130]), AR: receivable_facts([10, 0, 15, 16])})
        rows = d3.analyze_company(facts)["rows"]
        self.assertEqual(rows[1]["status"], d3.NA_NO_RECEIVABLES)
        self.assertEqual(rows[2]["status"], d3.NA_BAD_PRIOR)  # last year was unusable
        self.assertIsNotNone(rows[3]["dsri"])

    def test_no_sales_at_all(self):
        result = d3.analyze_company(company({AR: receivable_facts([10, 11])}))
        self.assertEqual(result["rows"], [])
        self.assertTrue(any("no annual sales" in n for n in result["notes"]))

    def test_fallback_to_second_sales_and_receivables_tag(self):
        facts = company({"Revenues": sales_facts([100, 112, 120, 130]),
                         "ReceivablesNetCurrent": receivable_facts([10, 14.2, 15, 16])})
        result = d3.analyze_company(facts)
        self.assertEqual(result["sales_tags"], ["Revenues"])
        self.assertEqual(result["receivable_tags"], ["ReceivablesNetCurrent"])
        self.assertEqual(round(result["rows"][1]["dsri"], 2), 1.27)

    def test_tag_that_covers_every_year_wins_over_a_better_ranked_partial_tag(self):
        # The top tag only has the two oldest years, Revenues has all four, so Revenues is used for all.
        facts = company({SALES: sales_facts([999, 999]),
                         "Revenues": sales_facts([100, 112, 120, 130]),
                         AR: receivable_facts([10, 14.2, 15, 16])})
        result = d3.analyze_company(facts)
        self.assertEqual(result["sales_tags"], ["Revenues"])
        self.assertEqual(result["rows"][0]["sales"], 100)

    def test_sales_tag_changed_between_years(self):
        # Old tag for 2021 and 2022, new tag for 2023 and 2024. No single tag covers all four years.
        facts = company({"SalesRevenueNet": sales_facts([100, 112]),
                         SALES: sales_facts([120, 130], start_year=2023),
                         AR: receivable_facts([10, 14.2, 15, 16])})
        result = d3.analyze_company(facts)
        self.assertEqual(sorted(result["sales_tags"]), sorted([SALES, "SalesRevenueNet"]))
        self.assertEqual([r["sales"] for r in result["rows"]], [100, 112, 120, 130])
        self.assertTrue(any("sales tag changed" in n for n in result["notes"]))

    def test_old_leftover_tag_does_not_pull_in_ancient_years(self):
        facts = company({SALES: sales_facts([100, 112, 120, 130]),
                         "SalesRevenueNet": sales_facts([50, 60, 70], start_year=2009),
                         AR: receivable_facts([10, 14.2, 15, 16])})
        result = d3.analyze_company(facts)
        self.assertEqual([r["period_end"][:4] for r in result["rows"]], ["2021", "2022", "2023", "2024"])

    def test_sales_is_a_full_year_and_receivables_is_a_snapshot(self):
        # A 9 month sales fact must be ignored. The 12 month one is used.
        nine_months = flow("2024-01-01", "2024-09-30", 90, 2024, "2024-11-01")
        sales = sales_facts([100, 112, 120, 130]) + [nine_months]
        result = d3.analyze_company(company({SALES: sales, AR: receivable_facts([10, 14.2, 15, 16])}))
        self.assertEqual(result["rows"][-1]["sales"], 130)
        self.assertEqual(result["rows"][-1]["receivables"], 16)

    def test_restatement_is_noted_and_latest_value_used(self):
        sales = sales_facts([100, 112, 120, 130])
        sales.append(flow("2022-01-01", "2022-12-31", 100, 2023, "2024-03-01"))  # same as first, no change
        sales.append(flow("2021-01-01", "2021-12-31", 90, 2023, "2024-03-01"))   # 2021 restated from 100 to 90
        result = d3.analyze_company(company({SALES: sales, AR: receivable_facts([10, 14.2, 15, 16])}))
        self.assertEqual(result["rows"][0]["sales"], 90)
        self.assertTrue(any("restated sales" in n and "2021-12-31" in n for n in result["notes"]))

    def test_financial_company_shows_no_index(self):
        facts = company({SALES: sales_facts([100, 112, 120, 130]), AR: receivable_facts([10, 14.2, 15, 16])})
        result = d3.analyze_company(facts, sic=6021)  # the SEC code for a national bank
        self.assertTrue(result["is_financial"])
        self.assertTrue(all(r["status"] == d3.NM_FINANCIAL and r["dsri"] is None for r in result["rows"]))

    def test_store_year_labels_follow_the_company(self):
        # Walmart style year ends on January 31 and is named after the year it ends in.
        sales = [flow(f"{y - 1}-02-01", f"{y}-01-31", 100 + y, y, f"{y}-03-15") for y in (2023, 2024, 2025, 2026)]
        ar = [snap(f"{y}-01-31", 5 + y % 10, y, f"{y}-03-15") for y in (2023, 2024, 2025, 2026)]
        rows = d3.analyze_company(company({SALES: sales, AR: ar}))["rows"]
        self.assertEqual([r["fiscal_year"] for r in rows], [2023, 2024, 2025, 2026])

    def test_inconsistent_company_labels_fall_back_to_date_rule(self):
        # Two years carry the same fy label, like Kroger. The date rule names January year ends after the year before.
        labels = {2023: 2022, 2024: 2024, 2025: 2025, 2026: 2025}
        sales = [flow(f"{y - 1}-02-01", f"{y}-01-31", 100 + y, labels[y], f"{y}-03-15") for y in (2023, 2024, 2025, 2026)]
        ar = [snap(f"{y}-01-31", 5 + y % 10, labels[y], f"{y}-03-15") for y in (2023, 2024, 2025, 2026)]
        result = d3.analyze_company(company({SALES: sales, AR: ar}))
        self.assertEqual([r["fiscal_year"] for r in result["rows"]], [2022, 2023, 2024, 2025])
        self.assertTrue(any("labels" in n for n in result["notes"]))

    def test_gap_in_years_stops_the_chain(self):
        # 2021, then a missing 2022, then 2023 and 2024. Only the two newest connected years are used.
        sales = [f for f in sales_facts([100, 112, 120, 130]) if not f["end"].startswith("2022")]
        result = d3.analyze_company(company({SALES: sales, AR: receivable_facts([10, 14.2, 15, 16])}))
        self.assertEqual([r["period_end"][:4] for r in result["rows"]], ["2023", "2024"])


class SalesSelection(unittest.TestCase):
    """The sales tag must be total revenue, not a small piece of it (the MetLife problem)."""

    def test_small_piece_is_skipped_for_the_bigger_total(self):
        # MetLife style: the first ranked tag covers every year but is about 3 percent of the total.
        facts = company({SALES: sales_facts([2, 2, 2, 2]),
                         "Revenues": sales_facts([70, 67, 71, 77]),
                         AR: receivable_facts([10, 14.2, 15, 16])})
        result = d3.analyze_company(facts)
        self.assertEqual(result["sales_tags"], ["Revenues"])
        self.assertEqual([r["sales"] for r in result["rows"]], [70, 67, 71, 77])

    def test_slightly_bigger_total_does_not_replace_the_first_choice(self):
        # Walmart style: Revenues is 1 percent above net sales. The ranked order is kept so
        # ordinary companies do not change.
        facts = company({SALES: sales_facts([100, 110, 120, 130]),
                         "Revenues": sales_facts([101, 111, 121, 131]),
                         AR: receivable_facts([10, 11, 12, 13])})
        self.assertEqual(d3.analyze_company(facts)["sales_tags"], [SALES])

    def test_bigger_tag_that_misses_a_year_is_not_used(self):
        # Revenues is huge but has only the two newest years, so it cannot give one definition for all years.
        facts = company({SALES: sales_facts([100, 110, 120, 130]),
                         "Revenues": sales_facts([900, 900], start_year=2023),
                         AR: receivable_facts([10, 11, 12, 13])})
        self.assertEqual(d3.analyze_company(facts)["sales_tags"], [SALES])

    def test_broker_total_revenue_tag_is_a_candidate(self):
        # Goldman Sachs style: only RevenuesNetOfInterestExpense exists.
        facts = company({"RevenuesNetOfInterestExpense": sales_facts([40, 42, 45, 50])})
        self.assertEqual(d3.analyze_company(facts)["sales_tags"], ["RevenuesNetOfInterestExpense"])


class ChangeNotes(unittest.TestCase):
    """Notes about a number that changed between filings must not call every change a restatement."""

    def test_small_change_is_a_restatement(self):
        # Honeywell style: 36.66B recast to 33.01B is a 10 percent move.
        note = d3.change_note("sales", "2023-12-31", [("2024-02-16", 36.66e9), ("2026-02-17", 33.01e9)])
        self.assertTrue(note.startswith("restated sales"))
        self.assertIn("36.66B", note)
        self.assertIn("33.01B", note)

    def test_change_under_one_percent_is_not_mentioned(self):
        self.assertIsNone(d3.change_note("sales", "2023-12-31", [("2024-02-16", 100.0), ("2025-02-16", 100.5)]))

    def test_single_filing_has_no_note(self):
        self.assertIsNone(d3.change_note("sales", "2023-12-31", [("2024-02-16", 100.0)]))

    def test_exactly_twenty_percent_is_still_a_restatement(self):
        note = d3.change_note("sales", "2023-12-31", [("2024-02-16", 100.0), ("2025-02-16", 80.0)])
        self.assertTrue(note.startswith("restated"))

    def test_big_jump_is_not_called_a_restatement(self):
        # AIG style: 56.44B, then 54.45B, then 30.00B. The last step is a 45 percent drop.
        history = [("2023-02-17", 56.437e9), ("2024-02-14", 54.45e9), ("2025-02-13", 29.996e9)]
        note = d3.change_note("sales", "2022-12-31", history)
        self.assertTrue(note.startswith("large unexplained difference"))
        self.assertNotIn("restated", note)
        self.assertIn("56.44B", note)
        self.assertIn("30.00B", note)

    def test_history_drops_repeated_values(self):
        sales = sales_facts([100, 112, 120, 130])
        sales.append(flow("2021-01-01", "2021-12-31", 100, 2022, "2023-03-01"))  # same number filed again
        sales.append(flow("2021-01-01", "2021-12-31", 90, 2023, "2024-03-01"))
        us_gaap = company({SALES: sales})["facts"]["us-gaap"]
        self.assertEqual([v for _, v in d3.value_history(us_gaap, SALES, "2021-12-31", False)], [100, 90])

    def test_big_jump_shows_up_in_the_company_notes(self):
        sales = sales_facts([100, 112, 120, 130])
        sales.append(flow("2021-01-01", "2021-12-31", 40, 2023, "2024-03-01"))  # 100 became 40
        result = d3.analyze_company(company({SALES: sales, AR: receivable_facts([10, 14.2, 15, 16])}))
        self.assertTrue(any(n.startswith("large unexplained difference") for n in result["notes"]))
        self.assertFalse(any(n.startswith("restated") for n in result["notes"]))


if __name__ == "__main__":
    unittest.main()
