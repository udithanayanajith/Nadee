import unittest
from datetime import date

from evaluate import Observation, evaluate
from schemas import Order, WhatIfConstraints
from service import PredictionService


class PlanningTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.service = PredictionService()
        cls.order = Order(
            order_quantity=10_000, handover_days=10, required_smv_total=12.5,
            order_value=2_500_000, available_lines=4, style="Polo", priority="Normal",
        )
        cls.shortage = cls.order.model_copy(update={"available_lines": 1})

    def test_existing_prediction_and_grade_mix(self):
        result = self.service.predict(self.order)
        rec = result["production_plan"]["recommended"]
        self.assertAlmostEqual(result["n1_analysis"]["percent"], 95.94, places=2)
        self.assertEqual(result["n1_analysis"]["target"], "order_status_acceptance_v2")
        self.assertEqual(rec["line_shifts"], 7)
        self.assertEqual(rec["grade_totals"], {"Jumper": 35, "A+": 28, "A": 28, "B": 21, "C": 7})
        self.assertEqual(rec["projection"]["expected_shortfall_by_handover"], 0)

    def test_prediction_defaults_to_normal_priority(self):
        payload = self.order.model_dump(exclude={"priority"})
        default_order = Order.model_validate(payload)
        self.assertEqual(default_order.priority, "Normal")
        self.assertEqual(self.service.predict(default_order), self.service.predict(self.order))
        for priority in ("Low", "High"):
            with self.subTest(priority=priority):
                legacy_order = Order.model_validate({**payload, "priority": priority})
                self.assertEqual(legacy_order.priority, priority)
                self.assertNotEqual(legacy_order.line_features(2, 8), default_order.line_features(2, 8))

    def test_intervention_costs_match_the_displayed_sample_rate_breakdown(self):
        options = {row["scenario_type"]: row for row in self.service.predict(self.order)["n2_analysis"]["options"]}
        self.assertEqual(options["Current"]["estimated_cost"], 0)
        self.assertEqual(options["Overtime"]["xai"]["cost_components"][0]["unit_rate"], 5000)
        self.assertEqual(options["Overtime"]["estimated_cost"], 10000)
        for name, option in options.items():
            with self.subTest(option=name):
                components = option["xai"]["cost_components"]
                for item in components:
                    self.assertAlmostEqual(item["quantity"] * item["unit_rate"], item["amount"], places=2)
                self.assertAlmostEqual(sum(item["amount"] for item in components), option["estimated_cost"], places=2)
        hybrid = {item["key"]: item for item in options["Hybrid"]["xai"]["cost_components"]}
        self.assertEqual(hybrid["labour"]["quantity"], options["Hybrid"]["added_workers"] * self.order.handover_days)
        self.assertEqual(hybrid["outsourcing"]["quantity"], options["Hybrid"]["outsourced_qty"])

    def test_shortage_separates_projected_output_from_assigned_target(self):
        result = self.service.predict(self.shortage)
        self.assertEqual(result["n1_analysis"]["decision"], "Accept")
        self.assertEqual(result["decision"], "RE-PLAN CAPACITY")
        rec = result["production_plan"]["recommended"]
        schedule = rec["daily_schedule"]
        self.assertEqual(sum(row["target_pieces"] for row in schedule), 10_000)
        self.assertEqual(sum(row["expected_pieces"] for row in schedule), 5_215)
        self.assertEqual(schedule[-1]["cumulative_expected"], rec["projection"]["expected_pieces_by_handover"])
        self.assertEqual(rec["projection"]["expected_shortfall_by_handover"], 4_785)
        self.assertEqual(rec["projection"]["expected_completion_days"], 20)

    def test_what_if_respects_limits_and_prices_full_staffing_horizon(self):
        limits = WhatIfConstraints(
            max_lines=4, max_shifts=2, extra_handover_days=5,
            cost_per_extra_line_shift=500, cost_per_extended_day=100,
        )
        result = self.service.what_if(self.shortage, limits)
        by_id = {row["id"]: row for row in result["alternatives"]}
        self.assertEqual(result["current"]["line_shifts"], 2)
        self.assertEqual(by_id["capacity"]["status"], "buffered")
        self.assertEqual(result["preferred_id"], "combined")
        for option in result["alternatives"]:
            with self.subTest(option=option["id"]):
                self.assertLessEqual(max(option["lines_by_shift"]), 4)
                self.assertLessEqual(option["extra_days"], 5)
                self.assertEqual(option["line_shifts"], sum(option["lines_by_shift"]))
                expected_cost = (option["total_line_shifts"] - 20) * 500 + option["extra_days"] * 100
                self.assertEqual(option["incremental_cost"], expected_cost)

    def test_grade_limit_can_prevent_staffing(self):
        result = self.service.what_if(self.shortage, WhatIfConstraints(
            max_lines=4, max_shifts=1, extra_handover_days=5,
            grade_slots={"Jumper": 20, "A+": 16, "A": 16, "B": 12, "C": 0},
        ))
        self.assertEqual(result["limiting_grades"], ["C"])
        self.assertEqual(result["max_staffable_line_shifts"], 0)
        self.assertEqual(result["alternatives"], [])
        self.assertEqual(result["current"]["expected_shortfall_by_handover"], 10_000)
        self.assertIsNone(result["current"]["expected_completion_days"])

    def test_one_shift_and_unknown_cost(self):
        result = self.service.what_if(self.shortage, WhatIfConstraints(max_lines=4, max_shifts=1))
        self.assertFalse(result["ranking_uses_cost"])
        self.assertEqual(result["current"]["lines_by_shift"], [1, 0])
        alternative = result["alternatives"][0]
        self.assertEqual(alternative["lines_by_shift"], [4, 0])
        self.assertIsNone(alternative["incremental_cost"])

    def test_holdout_evaluation_and_alternate_reference(self):
        result = evaluate([
            Observation(date(2026, 1, 1), self.shortage, 1, 240.0),
            Observation(date(2026, 2, 1), self.order, 1, 250.0),
            Observation(date(2026, 3, 1), self.shortage, 0, None),
        ], date(2026, 2, 1), self.service)
        self.assertEqual(result["holdout_orders"], 2)
        self.assertEqual(result["earlier_reference_orders"], 1)
        self.assertEqual(result["capacity"]["orders_with_observed_output"], 1)
        self.assertEqual(result["acceptance"]["roc_auc"], 1.0)
        summary = result["explanations"]["overall"]
        self.assertEqual(len(summary["acceptance_probability_points"]), 10)
        self.assertEqual(len(summary["planner_effects"]["grade_Jumper"]), 7)
        self.assertIsNotNone(summary["mean_top_three_acceptance_overlap"])


if __name__ == "__main__":
    unittest.main()
