"""Compare intervention options with the deployed selection and cost models."""
import math
import numpy as np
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


def analyze_intervention_options(n2_bundle, cost_model, n2_metrics, cost_metrics,
                                 profiles, quantity, handover_days,
                                 smv, order_value, style, priority):
    """Compare historical N2 intervention patterns using the fitted models.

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
    costs = np.maximum(0, cost_model.predict(X))
    estimator = n2_bundle["model"]
    selection_scores = estimator.predict_proba(X)[:, list(estimator.classes_).index(1)]
    model_name = n2_bundle["name"]
    result = []
    for row, cost, probability in zip(rows, costs, selection_scores):
        # Current resources carry no incremental intervention cost by definition.
        estimated_cost = 0.0 if row["scenario_type"] == "Current" else float(cost)
        result.append({
            **row,
            "estimated_cost": estimated_cost,
            "cost_per_piece": estimated_cost / max(quantity, 1),
            "cost_share_order_value": estimated_cost / max(order_value, 1) * 100,
            "selection_score": float(probability),
        })
    result.sort(key=lambda row: (-row["selection_score"], row["estimated_cost"]))
    lowest_cost = min(result, key=lambda row: row["estimated_cost"])
    lowest_added_cost = min(
        (row for row in result if row["scenario_type"] != "Current"),
        key=lambda row: row["estimated_cost"], default=None,
    )
    highest_selection = result[0]
    return {
        "available": True,
        "options": result,
        "lowest_cost": lowest_cost,
        "lowest_added_cost": lowest_added_cost,
        "top_selection": highest_selection,
        "model_name": model_name,
        "cost_model_name": type(cost_model).__name__,
        "validation_auc": n2_metrics.get("roc_auc"),
        "validation_brier": n2_metrics.get("brier_score"),
        "cost_mae": (cost_metrics or {}).get("mae"),
        "scope_note": (
            "The model selection score indicates how closely an option matches intervention patterns learned during model development; "
            "costs use the trained cost model and should be checked against current rates."
        ),
    }
