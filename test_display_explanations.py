"""Evidence checks for concise explanations on real assessment results."""
import copy
import json
import math
import re
import unittest

from schemas import Order
from service import PredictionService
from xai.display import build_display_explanations


DISPLAY_KEYS = {
    "acceptance", "capacity", "shifts", "grade_mix", "schedule", "intervention_costs",
}


class DisplayExplanationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.service = PredictionService()
        cls.order = Order(
            order_quantity=10_000, handover_days=10, required_smv_total=12.5,
            order_value=2_500_000, available_lines=4, style="Polo", priority="Normal",
        )
        cls.sample = cls.service.predict(cls.order)
        cls.shortage = cls.service.predict(cls.order.model_copy(update={"available_lines": 1}))
        cls.expected_only = cls.service.predict(cls.order.model_copy(update={"available_lines": 2}))
        cls.one_shift = cls.service.predict(cls.order.model_copy(update={"order_quantity": 500}))

    def assertMentionsNumber(self, text, expected, tolerance=0.051):
        numbers = [float(value) for value in re.findall(r"(?<![A-Za-z])\d+(?:\.\d+)?", text.replace(",", ""))]
        self.assertTrue(
            any(abs(value - expected) <= tolerance for value in numbers),
            f"Expected the explanation to contain {expected}: {text}",
        )

    def test_real_sample_exposes_six_short_plain_strings(self):
        explanations = self.sample["display_explanations"]
        self.assertEqual(set(explanations), DISPLAY_KEYS)
        for key, sentence in explanations.items():
            with self.subTest(key=key):
                self.assertIsInstance(sentence, str)
                self.assertTrue(sentence.strip())
                # Decimal points do not split sentences; sentence-ending punctuation does.
                sentences = [part for part in re.split(r"[.!?](?:\s+|$)", sentence) if part.strip()]
                self.assertIn(len(sentences), (1, 2))
                self.assertNotRegex(sentence.lower(), r"\bnan\b|\binfinity\b")

    def test_acceptance_uses_strongest_actual_one_input_comparison(self):
        contrasts = self.sample["xai"]["predicted_probability"]["one_input_contrasts"]
        strongest = max(contrasts, key=lambda row: abs(row["comparison_probability"] - row["submitted_probability"]))
        self.assertEqual(strongest["input"], "available_lines")
        text = self.sample["display_explanations"]["acceptance"]
        self.assertIn("accept", text.lower())
        self.assertIn("line", text.lower())
        self.assertIn("percentage point", text.lower())
        self.assertMentionsNumber(text, strongest["observed"], 0)
        self.assertMentionsNumber(text, strongest["comparison"], 0)
        self.assertMentionsNumber(text, strongest["submitted_probability"] * 100)
        self.assertMentionsNumber(text, strongest["comparison_probability"] * 100)
        self.assertMentionsNumber(text, abs(strongest["effect_pp"]))

    def test_acceptance_direction_ignores_precomputed_effect_sign_and_order(self):
        original = self.sample["display_explanations"]["acceptance"]
        changed = copy.deepcopy(self.sample)
        contrasts = changed["xai"]["predicted_probability"]["one_input_contrasts"]
        contrasts.reverse()
        for row in contrasts:
            row["effect_pp"] = -row["effect_pp"]
        self.assertEqual(build_display_explanations(changed)["acceptance"], original)

    def test_acceptance_skips_invalid_probabilities(self):
        changed = copy.deepcopy(self.sample)
        contrasts = changed["xai"]["predicted_probability"]["one_input_contrasts"]
        for probability in (float("nan"), float("inf"), -1, 2):
            invalid = dict(contrasts[0], input="priority", observed="Normal", comparison="High",
                           submitted_value="Normal", reference_value="High",
                           comparison_probability=probability, effect_pp=1_000_000)
            contrasts.insert(0, invalid)
        self.assertEqual(
            build_display_explanations(changed)["acceptance"],
            self.sample["display_explanations"]["acceptance"],
        )

    def test_conservative_capacity_uses_selected_rate_and_one_fewer(self):
        plan = self.sample["production_plan"]
        rec = plan["recommended"]
        self.assertEqual(rec["line_shifts"], 7)
        text = self.sample["display_explanations"]["capacity"]
        self.assertRegex(text.lower(), r"conservative|lower")
        self.assertMentionsNumber(text, plan["daily_target"], 0)
        self.assertMentionsNumber(text, rec["line_shifts"], 0)
        self.assertMentionsNumber(text, plan["rate_low"])
        self.assertMentionsNumber(text, (rec["line_shifts"] - 1) * plan["rate_low"])
        self.assertLess((rec["line_shifts"] - 1) * plan["rate_low"], plan["daily_target"])
        self.assertGreaterEqual(rec["line_shifts"] * plan["rate_low"], plan["daily_target"])

    def test_expected_output_capacity_explains_median_basis(self):
        plan = self.expected_only["production_plan"]
        self.assertEqual(plan["recommended"]["name"], "Median-rate plan")
        text = self.expected_only["display_explanations"]["capacity"]
        self.assertRegex(text.lower(), r"expected|median")
        self.assertRegex(text.lower(), r"conservative|lower")
        self.assertMentionsNumber(text, plan["rate_median"])
        self.assertMentionsNumber(text, plan["daily_target"], 0)
        self.assertMentionsNumber(text, plan["recommended"]["line_shifts"], 0)

    def test_shortfall_uses_maximum_capacity_and_reports_uncovered_target(self):
        plan = self.shortage["production_plan"]
        rec = plan["recommended"]
        self.assertEqual(rec["line_shifts"], plan["max_line_shifts"])
        text = self.shortage["display_explanations"]["capacity"]
        self.assertRegex(text.lower(), r"short|below|cannot|insufficient")
        self.assertMentionsNumber(text, rec["line_shifts"], 0)
        self.assertMentionsNumber(text, plan["rate_median"])
        self.assertMentionsNumber(text, plan["daily_target"] - rec["basis_daily_output"])

    def test_shifts_use_current_basis_and_actual_line_split(self):
        for result in (self.sample, self.shortage, self.one_shift):
            plan = result["production_plan"]
            rec = plan["recommended"]
            text = result["display_explanations"]["shifts"]
            with self.subTest(lines=plan["available_lines"], shifts=rec["shifts"]):
                basis_rate = rec["basis_daily_output"] / rec["line_shifts"]
                self.assertMentionsNumber(text, plan["available_lines"] * basis_rate)
                for shift in rec["shift_summary"]:
                    self.assertMentionsNumber(text, shift["line_count"], 0)
                self.assertIn("shift", text.lower())
        self.assertEqual(self.one_shift["production_plan"]["recommended"]["shifts"], 1)

    def test_fixed_grade_mix_describes_required_slots_separately_from_assignments(self):
        rec = self.sample["production_plan"]["recommended"]
        text = self.sample["display_explanations"]["grade_mix"]
        self.assertRegex(text.lower(), r"fixed|factory")
        self.assertIn("slot", text.lower())
        self.assertRegex(text.lower(), r"assign|roster|named employee")
        self.assertMentionsNumber(text, rec["line_shifts"], 0)
        self.assertMentionsNumber(text, rec["required_operators"], 0)
        for grade, slots in rec["grade_mix_per_line_shift"].items():
            self.assertIn(grade, text)
            self.assertEqual(rec["grade_totals"][grade], slots * rec["line_shifts"])
        self.assertEqual(rec["required_operators"], sum(rec["grade_totals"].values()))

    def test_schedule_distinguishes_order_targets_from_shortfall_forecasts(self):
        rec = self.shortage["production_plan"]["recommended"]
        schedule = rec["daily_schedule"]
        text = self.shortage["display_explanations"]["schedule"]
        self.assertIn("target", text.lower())
        self.assertRegex(text.lower(), r"forecast|expected")
        self.assertRegex(text.lower(), r"round|floor|whole")
        self.assertMentionsNumber(text, sum(row["target_pieces"] for row in schedule), 0)
        self.assertMentionsNumber(text, sum(row["expected_pieces"] for row in schedule), 0)
        self.assertMentionsNumber(text, self.shortage["handover_days"], 0)
        self.assertEqual(sum(row["target_pieces"] for row in schedule), 10_000)
        self.assertEqual(sum(row["expected_pieces"] for row in schedule), 5_215)
        self.assertEqual(rec["projection"]["expected_shortfall_by_handover"], 4_785)

    def test_intervention_cost_uses_only_options_returned_for_order(self):
        changed = copy.deepcopy(self.sample)
        options = changed["n2_analysis"]["options"]
        baseline = next(row for row in options if row["scenario_type"] == "Current")
        cheapest = min((row for row in options if row["scenario_type"] != "Current"),
                       key=lambda row: row["estimated_cost"])
        text = build_display_explanations(changed)["intervention_costs"]
        self.assertIn("estimat", text.lower())
        self.assertIn(cheapest["label"].lower(), text.lower())
        self.assertMentionsNumber(text, baseline["estimated_cost"])
        self.assertMentionsNumber(text, cheapest["estimated_cost"])
        # Cached summary pointers are not independent evidence for another option.
        changed["n2_analysis"]["lowest_added_cost"] = {
            "scenario_type": "Not_Returned", "label": "Unavailable option", "estimated_cost": 0.01,
        }
        self.assertEqual(build_display_explanations(changed)["intervention_costs"], text)

    def test_missing_evidence_omits_individual_keys(self):
        for section, missing_keys in (
            ("n2_analysis", {"intervention_costs"}),
            ("production_plan", {"capacity", "shifts", "grade_mix", "schedule"}),
        ):
            changed = copy.deepcopy(self.sample)
            del changed[section]
            explanations = build_display_explanations(changed)
            with self.subTest(section=section):
                self.assertTrue(missing_keys.isdisjoint(explanations))
                self.assertIn("acceptance", explanations)
        changed = copy.deepcopy(self.sample)
        changed["xai"]["predicted_probability"]["one_input_contrasts"] = []
        self.assertNotIn("acceptance", build_display_explanations(changed))
        self.assertIn("capacity", build_display_explanations(changed))

    def test_no_evidence_and_unavailable_models_are_omitted(self):
        self.assertEqual(build_display_explanations({}), {})
        self.assertEqual(build_display_explanations({
            "n1_analysis": {"available": False}, "n2_analysis": {"available": False},
            "production_plan": None, "xai": None,
        }), {})
        changed = copy.deepcopy(self.sample)
        changed["n1_analysis"]["available"] = False
        changed["n2_analysis"]["available"] = False
        explanations = build_display_explanations(changed)
        self.assertNotIn("acceptance", explanations)
        self.assertNotIn("intervention_costs", explanations)

    def test_builder_preserves_original_prediction_and_evidence(self):
        result = copy.deepcopy(self.sample)
        before = json.dumps(result, sort_keys=True, allow_nan=False)
        explanations = build_display_explanations(result)
        self.assertEqual(json.dumps(result, sort_keys=True, allow_nan=False), before)
        self.assertEqual(explanations, self.sample["display_explanations"])
        self.assertTrue(math.isfinite(self.sample["n1_analysis"]["probability"]))
        self.assertAlmostEqual(self.sample["n1_analysis"]["probability"], 0.9594034652980048)


if __name__ == "__main__":
    unittest.main()
