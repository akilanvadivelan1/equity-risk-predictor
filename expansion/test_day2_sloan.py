"""Offline tests for Day 2. Uses small made-up companyfacts samples, no network."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(__file__))
import day2_sloan_accruals as d2


def flow(start, end, val, fy, filed):
    return {"start": start, "end": end, "val": val, "form": "10-K", "fp": "FY", "filed": filed, "fy": fy, "accn": "x"}


def snap(end, val, fy, filed):
    return {"end": end, "val": val, "form": "10-K", "fp": "FY", "filed": filed, "fy": fy, "accn": "x"}


def company(net_income, cash_flow, assets, extra=None):
    us = {
        "NetIncomeLoss": {"units": {"USD": net_income}},
        "NetCashProvidedByUsedInOperatingActivities": {"units": {"USD": cash_flow}},
        "Assets": {"units": {"USD": assets}},
    }
    us.update(extra or {})
    return {"entityName": "Sample", "facts": {"us-gaap": us}}


# Walmart style years (end January 31). Fiscal 2024, 2025 and 2026.
STORE = company(
    net_income=[
        flow("2023-02-01", "2024-01-31", 100, 2024, "2024-03-15"),
        flow("2024-02-01", "2025-01-31", 200, 2025, "2025-03-14"),
        flow("2025-02-01", "2026-01-31", 300, 2026, "2026-03-13"),
    ],
    cash_flow=[
        flow("2023-02-01", "2024-01-31", 150, 2024, "2024-03-15"),
        flow("2024-02-01", "2025-01-31", 150, 2025, "2025-03-14"),  # 75 percent of 200, flag
        flow("2025-02-01", "2026-01-31", 240, 2026, "2026-03-13"),  # exactly 80 percent of 300, no flag
    ],
    assets=[
        snap("2023-01-31", 1000, 2023, "2023-03-17"),
        snap("2024-01-31", 1200, 2024, "2024-03-15"),
        snap("2025-01-31", 1400, 2025, "2025-03-14"),
        snap("2026-01-31", 1800, 2026, "2026-03-13"),
    ],
)


class RatioMath(unittest.TestCase):
    def test_ratio_uses_average_assets(self):
        # accruals 60 - 20 = 40, average assets (900 + 1100) / 2 = 1000
        self.assertAlmostEqual(d2.sloan_accrual_ratio(60, 20, 1100, 900), 0.04)

    def test_negative_accruals_give_negative_ratio(self):
        self.assertAlmostEqual(d2.sloan_accrual_ratio(50, 150, 1000, 1000), -0.10)

    def test_loss_year_still_has_a_ratio(self):
        # net loss of 30, cash flow of 10, accruals -40, average assets 800
        self.assertAlmostEqual(d2.sloan_accrual_ratio(-30, 10, 800, 800), -0.05)

    def test_missing_input_gives_none(self):
        self.assertIsNone(d2.sloan_accrual_ratio(None, 20, 1100, 900))
        self.assertIsNone(d2.sloan_accrual_ratio(60, 20, 1100, None))

    def test_zero_or_negative_average_assets_gives_none(self):
        self.assertIsNone(d2.sloan_accrual_ratio(60, 20, 0, 0))
        self.assertIsNone(d2.sloan_accrual_ratio(60, 20, -5, 1))


class FlagLogic(unittest.TestCase):
    def test_below_80_percent_is_flagged(self):
        self.assertEqual(d2.cash_below_profit_flag(100, 79), d2.FLAG)

    def test_exactly_80_percent_is_not_flagged(self):
        self.assertEqual(d2.cash_below_profit_flag(100, 80), d2.OK)

    def test_cash_above_profit_is_ok(self):
        self.assertEqual(d2.cash_below_profit_flag(100, 150), d2.OK)

    def test_negative_cash_with_positive_profit_is_flagged(self):
        self.assertEqual(d2.cash_below_profit_flag(100, -5), d2.FLAG)

    def test_zero_net_income_is_not_meaningful(self):
        self.assertEqual(d2.cash_below_profit_flag(0, 0), d2.NM_LOSS)
        self.assertEqual(d2.cash_below_profit_flag(0, 50), d2.NM_LOSS)

    def test_loss_is_not_meaningful_even_when_the_math_would_flag(self):
        # -90 < 0.8 * -100 = -80 would be True, but the company burned less cash than it lost
        self.assertEqual(d2.cash_below_profit_flag(-100, -90), d2.NM_LOSS)

    def test_financial_company_is_not_meaningful(self):
        self.assertEqual(d2.cash_below_profit_flag(57, -148, is_financial=True), d2.NM_FINANCIAL)

    def test_missing_data_gives_none(self):
        self.assertIsNone(d2.cash_below_profit_flag(None, 5))
        self.assertIsNone(d2.cash_below_profit_flag(5, None))


class WholeCompany(unittest.TestCase):
    def setUp(self):
        self.result = d2.analyze_company(STORE)
        self.rows = {r["fiscal_year"]: r for r in self.result["rows"]}

    def test_walmart_style_year_labels(self):
        # The year ending 2025-01-31 is "fiscal 2025" for a Walmart style company
        self.assertEqual(sorted(self.rows), [2024, 2025, 2026])
        self.assertEqual(self.rows[2025]["period_end"], "2025-01-31")

    def test_target_style_year_labels(self):
        # Target calls the year ending 2025-02-01 "fiscal 2024"
        tgt = company(
            net_income=[flow("2024-02-04", "2025-02-01", 4, 2024, "2025-03-12")],
            cash_flow=[flow("2024-02-04", "2025-02-01", 7, 2024, "2025-03-12")],
            assets=[snap("2024-02-03", 55, 2023, "2024-03-13"), snap("2025-02-01", 57, 2024, "2025-03-12")],
        )
        row = d2.analyze_company(tgt)["rows"][0]
        self.assertEqual(row["fiscal_year"], 2024)
        self.assertEqual(row["assets_start"], 55)  # 52 week year, 364 days apart

    def test_ratio_in_a_full_company(self):
        # fiscal 2025: accruals 200 - 150 = 50, average assets (1400 + 1200) / 2 = 1300
        self.assertAlmostEqual(self.rows[2025]["ratio"], 50 / 1300)

    def test_flag_in_a_full_company(self):
        self.assertEqual(self.rows[2025]["status"], d2.FLAG)
        self.assertEqual(self.rows[2026]["status"], d2.OK)
        self.assertEqual(self.rows[2024]["status"], d2.OK)

    def test_extra_year_of_assets_supplies_the_oldest_start(self):
        # Fiscal 2024 only has a ratio because the 2023-01-31 balance sheet was pulled too
        self.assertEqual(self.rows[2024]["assets_start"], 1000)
        self.assertIsNotNone(self.rows[2024]["ratio"])

    def test_missing_prior_assets_gives_no_ratio_but_keeps_flag(self):
        c = company(
            net_income=[flow("2024-01-01", "2024-12-31", 100, 2024, "2025-02-01")],
            cash_flow=[flow("2024-01-01", "2024-12-31", 50, 2024, "2025-02-01")],
            assets=[snap("2024-12-31", 900, 2024, "2025-02-01")],
        )
        row = d2.analyze_company(c)["rows"][0]
        self.assertIsNone(row["ratio"])
        self.assertEqual(row["status"], d2.FLAG)

    def test_gap_in_assets_history_is_not_papered_over(self):
        # Assets exist for 2022 and 2024 but not 2023. 2024 must not use the 2022 number.
        c = company(
            net_income=[flow("2024-01-01", "2024-12-31", 100, 2024, "2025-02-01")],
            cash_flow=[flow("2024-01-01", "2024-12-31", 100, 2024, "2025-02-01")],
            assets=[snap("2022-12-31", 800, 2022, "2023-02-01"), snap("2024-12-31", 900, 2024, "2025-02-01")],
        )
        self.assertIsNone(d2.analyze_company(c)["rows"][0]["assets_start"])

    def test_loss_company_row(self):
        c = company(
            net_income=[flow("2024-01-01", "2024-12-31", -100, 2024, "2025-02-01")],
            cash_flow=[flow("2024-01-01", "2024-12-31", -90, 2024, "2025-02-01")],
            assets=[snap("2023-12-31", 500, 2023, "2024-02-01"), snap("2024-12-31", 500, 2024, "2025-02-01")],
        )
        row = d2.analyze_company(c)["rows"][0]
        self.assertEqual(row["status"], d2.NM_LOSS)
        self.assertIsNone(row["cash_to_profit"])
        self.assertAlmostEqual(row["ratio"], -10 / 500)

    def test_bank_is_detected_by_tags_not_by_name(self):
        deposits = {"Deposits": {"units": {"USD": [snap("2024-12-31", 9, 2024, "2025-02-01")]}}}
        bank = company(
            net_income=[flow("2024-01-01", "2024-12-31", 57, 2024, "2025-02-01")],
            cash_flow=[flow("2024-01-01", "2024-12-31", -148, 2024, "2025-02-01")],
            assets=[snap("2023-12-31", 4000, 2023, "2024-02-01"), snap("2024-12-31", 4400, 2024, "2025-02-01")],
            extra=deposits,
        )
        result = d2.analyze_company(bank)
        self.assertTrue(result["is_financial"])
        self.assertEqual(result["rows"][0]["status"], d2.NM_FINANCIAL)

    def test_normal_company_is_not_financial(self):
        self.assertFalse(self.result["is_financial"])


if __name__ == "__main__":
    unittest.main()
