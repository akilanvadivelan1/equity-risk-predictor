"""Offline tests for the Day 1 parsing logic. Uses a tiny made-up companyfacts sample, no network."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(__file__))
import day1_pull_income_cashflow as d1


def fact(start, end, val, form="10-K", fp="FY", filed="2025-01-01"):
    return {"start": start, "end": end, "val": val, "form": form, "fp": fp, "filed": filed, "accn": "x"}


SAMPLE = {
    "entityName": "Sample Co",
    "facts": {"us-gaap": {
        "NetIncomeLoss": {"units": {"USD": [
            fact("2022-10-02", "2023-09-30", 100, filed="2023-11-01"),
            fact("2022-10-02", "2023-09-30", 105, filed="2024-11-01"),  # restated in a later 10-K
            fact("2023-10-01", "2024-09-28", -50),                      # a loss must stay negative
            fact("2023-10-01", "2024-06-29", 999, form="10-Q", fp="Q3"),  # 9 month figure, ignore
            fact("2024-10-01", "2025-09-27", 70),
            fact("2025-06-29", "2025-09-27", 5),                        # 3 month figure tagged FY, ignore
        ]}},
        # no NetCashProvidedByUsedInOperatingActivities, only the fallback tag
        "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations": {"units": {"USD": [
            fact("2024-10-01", "2025-09-27", 80),
        ]}},
    }},
}


class Day1Tests(unittest.TestCase):
    def test_dedupe_keeps_latest_filed(self):
        years = d1.extract_company(SAMPLE)["metrics"]["net_income"]["years"]
        self.assertEqual([y["value_usd"] for y in years], [105, -50, 70])

    def test_only_full_year_10k(self):
        years = d1.extract_company(SAMPLE)["metrics"]["net_income"]["years"]
        self.assertNotIn(999, [y["value_usd"] for y in years])
        self.assertNotIn(5, [y["value_usd"] for y in years])

    def test_keeps_only_most_recent_years(self):
        self.assertEqual(len(d1.extract_company(SAMPLE, years=2)["metrics"]["net_income"]["years"]), 2)

    def test_fallback_tag_used(self):
        m = d1.extract_company(SAMPLE)["metrics"]["operating_cash_flow"]
        self.assertEqual(m["tag"], "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations")
        self.assertEqual(m["years"][0]["value_usd"], 80)

    def test_missing_concept_is_reported_not_zero(self):
        m = d1.extract_company({"facts": {"us-gaap": {}}})["metrics"]["net_income"]
        self.assertIsNone(m["tag"])
        self.assertEqual(m["years"], [])

    def test_fiscal_year_uses_period_end(self):
        self.assertEqual(d1.fiscal_year_from_end_date("2025-09-27"), 2025)  # Apple style
        self.assertEqual(d1.fiscal_year_from_end_date("2025-02-01"), 2024)  # Target style
        self.assertEqual(d1.fiscal_year_from_end_date("2025-01-31"), 2024)  # Walmart style
        self.assertEqual(d1.fiscal_year_from_end_date("2024-12-31"), 2024)

    def test_money_format(self):
        self.assertEqual(d1.money(-42_010_000_000), "-42.01B")
        self.assertEqual(d1.money(450_000_000), "450M")
        self.assertEqual(d1.money(None), "n/a")


if __name__ == "__main__":
    unittest.main()
