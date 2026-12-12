import json
from pathlib import Path

import joblib
import pandas as pd

from capacity import FACTORY_SHIFTS_PER_DAY, build_capacity_plan, estimate_capacity_rates
from features import CAPACITY_MODEL_FEATURES, FEASIBILITY_MODEL_TARGET, LINE_MODEL_FEATURES, make_capacity_features
from interventions import analyze_intervention_options
from schemas import Order
from what_if import compare_capacity_options
from xai.capacity import explain_rate
from xai.display import build_display_explanations
from xai.planning import explain_plan
from xai.probability import explain_probability

ROOT = Path(__file__).resolve().parent


class PredictionService:
    def __init__(self):
        assets = ROOT / "artifacts"
        self.reference = json.loads((assets / "reference.json").read_text(encoding="utf-8"))
        self.wording = json.loads((ROOT / "xai" / "sentences.json").read_text(encoding="utf-8"))
        self.line = joblib.load(assets / "line_feasibility_model.pkl")
        self.capacity = joblib.load(assets / "line_shift_capacity_model.pkl")
        self.n2 = joblib.load(assets / "best_n2_model.pkl")
        self.cost = joblib.load(assets / "best_cost_model.pkl")
        if (self.line["target"] != FEASIBILITY_MODEL_TARGET or self.line["features"] != LINE_MODEL_FEATURES
                or self.capacity["features"] != CAPACITY_MODEL_FEATURES
                or list(self.line["model"].classes_) != [0, 1]):
            raise ValueError("The deployed artifacts do not match the inference feature or target contract.")
        self.baseline = Order(**self.reference["reference_order"])

    def plan(self, order, schedule=True):
        return build_capacity_plan(
            self.reference, order.order_quantity, order.handover_days, order.required_smv_total,
            order.style, order.available_lines, FACTORY_SHIFTS_PER_DAY, self.reference["shift_hours"],
            order.order_value, order.priority, self.capacity, schedule=schedule,
        )

    def capacity_features(self, order):
        return make_capacity_features(
            order.order_quantity, order.handover_days, order.required_smv_total,
            order.order_value, order.style, order.priority, order.available_lines,
            FACTORY_SHIFTS_PER_DAY, self.reference["shift_hours"],
        )

    def capacity_rates(self, order):
        return estimate_capacity_rates(
            self.reference, order.style, order.required_smv_total, self.reference["shift_hours"],
            self.capacity, self.capacity_features(order),
        )

    def what_if(self, order, constraints):
        measured = constraints.measured_expected_rate is not None
        get_rates = self.capacity_rates
        if measured:
            def get_rates(_order):
                return {
                    "rate_median": constraints.measured_expected_rate,
                    "rate_low": constraints.measured_lower_rate,
                    "capacity_source": "Planner-entered factory output per line-shift",
                    "outside_capacity_range": [],
                }
        result = compare_capacity_options(order, constraints, get_rates)
        return {
            **result,
            "data_provenance": (
                "Uses the factory rates you entered. Confirm that they apply to this style and every proposed line-shift."
                if measured else self.reference["data_note"]
            ),
        }

    def predict(self, order):
        hours = self.reference["shift_hours"]
        plan = self.plan(order)
        probability, px = explain_probability(order, self.baseline, self.line, hours, FACTORY_SHIFTS_PER_DAY, self.wording)
        threshold = self.line["accept_threshold"]
        metrics = self.reference["line_metrics"]
        n1 = {"available": True, "probability": probability, "percent": probability * 100,
              "decision": "Accept" if probability >= threshold else "Reject", "model_name": self.line["name"],
              "target": FEASIBILITY_MODEL_TARGET, "threshold": threshold, "capacity_assumption": {
                  "lines": order.available_lines, "shifts_per_day": FACTORY_SHIFTS_PER_DAY,
              },
              "outside_training_ranges": px["outside_training_ranges"],
              "validation_auc": metrics["roc_auc"], "validation_brier": metrics["brier_score"],
              "scope_note": px["sentences"][0], "extrapolation_note": px["sentences"][-1] if px["outside_training_ranges"] else None}
        n2 = analyze_intervention_options(
            self.n2, self.cost, self.reference["n2_metrics"], self.reference["cost_metrics"],
            self.reference["scenario_profiles"], order.order_quantity, order.handover_days,
            order.required_smv_total, order.order_value, order.style, order.priority,
        )
        alternative_days = order.handover_days + (1 if order.handover_days < 3660 else -1)
        alternative_order = order.model_copy(update={"handover_days": alternative_days})
        capacity_row = self.capacity_features(order)
        rate = explain_rate(self.capacity, self.reference, order.style,
            pd.DataFrame([capacity_row], columns=self.capacity["features"]), order.required_smv_total,
            hours, plan["outside_capacity_range"], self.wording)
        planning = explain_plan(
            order, plan, alternative_order, alternative_days, rate, self.wording,
            self.baseline, lambda replay_order: self.plan(replay_order, schedule=False),
        )
        xai = {"predicted_probability": px, **planning}
        result = {
            "order_quantity": order.order_quantity, "handover_days": order.handover_days,
            "estimated_smv": order.required_smv_total, "estimated_order_value": order.order_value,
            "estimated_workload": order.order_quantity * order.required_smv_total,
            "capacity_ratio": plan["recommended"]["capacity_ratio"], "style": order.style, "priority": order.priority,
            "production_plan": plan, "n1_analysis": n1, "n2_analysis": n2, "decision": plan["decision"],
            "workforce": {"available": False, "message": "Grade totals describe required staffing slots. Live roster availability requires supervisor confirmation."},
            "data_provenance": self.reference["data_note"], "xai": xai,
            "explanation": [s for section in xai.values() for s in section["sentences"]],
        }
        display = build_display_explanations(result)
        if display:
            result["display_explanations"] = display
        return result
