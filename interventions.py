"""Compare intervention patterns and calculate costs from sample unit rates."""
import math
from decimal import Decimal, ROUND_HALF_UP

import pandas as pd

from features import build_order_features, make_intervention_features

SCENARIO_LABELS = {
    "Current": "Current resources",
    "Extra_Workers": "Add workers",
    "Hybrid": "Hybrid support",
    "Machine_Adjust": "Machine adjustment",
    "Outsourcing": "Outsource a portion",
    "Overtime": "Overtime",
}


def _money(value):
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _cost_breakdown(row, rates, quantity, handover_days, order_value):
    unit_value = Decimal(str(order_value)) / quantity
    outsourcing_percent = Decimal(str(rates["outsourcing"]["rate"]))
    outsourced_piece_rate = _money(unit_value * outsourcing_percent / 100)
    cost_inputs = (
        ("labour", "Extra worker pay", row["added_workers"] * handover_days, "worker-days"),
        ("hiring", "Hiring", row["added_workers"], "workers"),
        ("overtime", "Overtime", row["overtime_hours"], "hours"),
        ("machines", "Machine adjustment", row["added_machines"], "machines"),
        ("outsourcing", "Outsourcing", row["outsourced_qty"], "pieces"),
    )
    components = []
    total = Decimal("0")
    for key, label, units, unit_label in cost_inputs:
        if not units:
            continue
        rate = outsourced_piece_rate if key == "outsourcing" else Decimal(str(rates[key]["rate"]))
        amount = _money(Decimal(str(units)) * rate)
        total += amount
        components.append({
            "key": key, "label": label, "quantity": units, "unit": unit_label,
            "unit_rate": float(rate), "amount": float(amount), "sample": rates[key],
        })
    return float(total), components


def analyze_intervention_options(n2_bundle, n2_metrics, cost_reference,
                                 profiles, quantity, handover_days,
                                 smv, order_value, style, priority):
    """Score familiar intervention patterns and price them from sample averages.

    Scenario sizes come from per-scenario medians in recorded intervention rows.
    The N2 score means similarity to historically selected scenarios; it is not
    an estimate that the intervention will improve on-time delivery.
    """
    scenario_types = list(n2_bundle["scenario_encoding"])
    profile = n2_bundle["profile"]
    base = build_order_features(
        quantity, handover_days, smv, order_value, style, priority, profile,
    )
    rows = []
    feature_rows = []
    for scenario_type in scenario_types:
        pattern = profiles[scenario_type]
        scenario = {
            "scenario_type": scenario_type,
            "added_workers": float(pattern["added_workers"]),
            "overtime_hours": float(pattern["overtime_hours"]),
            "added_machines": float(pattern["added_machines"]),
            "outsourced_qty": float(min(
                quantity, math.ceil(pattern["outsourced_fraction"] * quantity),
            )),
        }
        features = make_intervention_features(base, scenario, profile)
        feature_rows.append(features)
        rows.append({
            "scenario_type": scenario_type,
            "label": SCENARIO_LABELS.get(scenario_type, scenario_type.replace("_", " ")),
            **scenario,
        })

    X = pd.DataFrame(feature_rows, columns=n2_bundle["features"])
    estimator = n2_bundle["model"]
    selection_scores = estimator.predict_proba(X)[:, list(estimator.classes_).index(1)]
    model_name = n2_bundle["name"]
    result = []
    for row, probability in zip(rows, selection_scores):
        estimated_cost, components = _cost_breakdown(
            row, cost_reference["rates"], quantity, handover_days, order_value,
        )
        result.append({
            **row,
            "estimated_cost": estimated_cost,
            "cost_per_piece": estimated_cost / max(quantity, 1),
            "cost_share_order_value": estimated_cost / max(order_value, 1) * 100,
            "selection_score": float(probability),
            "cost_available": True,
            "xai": {
                "outsourced_share_percent": profiles[row["scenario_type"]]["outsourced_fraction"] * 100,
                "order_quantity": quantity,
                "order_value": order_value,
                "handover_days": handover_days,
                "cost_components": components,
            },
        })
    result.sort(key=lambda row: (-row["selection_score"], row["estimated_cost"]))
    lowest_cost = min(result, key=lambda row: row["estimated_cost"])
    lowest_added_cost = min(
        (row for row in result if row["scenario_type"] != "Current" and row["cost_available"]),
        key=lambda row: row["estimated_cost"], default=None,
    )
    highest_selection = result[0]
    return {
        "available": True,
        "data_source": "generated_sample_records",
        "options": result,
        "lowest_cost": lowest_cost,
        "lowest_added_cost": lowest_added_cost,
        "top_selection": highest_selection,
        "model_name": model_name,
        "cost_model_name": "Dataset average unit rates",
        "validation_auc": n2_metrics.get("roc_auc"),
        "validation_brier": n2_metrics.get("brier_score"),
        "scope_note": (
            "Resource quantities and unit rates come from generated sample data. "
            "Actual costs depend on factory rates and supplier quotes."
        ),
    }
