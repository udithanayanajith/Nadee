"""Inference features used by the deployed estimators."""

SCENARIO_ENCODING = {
    name: index
    for index, name in enumerate(
        ["Current", "Extra_Workers", "Hybrid", "Machine_Adjust", "Outsourcing", "Overtime"]
    )
}
STYLE_ENCODING = {"Hoodie": 0, "Jacket": 1, "Legging": 2, "Polo": 3, "T-Shirt": 4}
PRIORITY_ENCODING = {"Low": 0, "Normal": 1, "High": 2}
STYLE_CAPACITY_FACTOR = {"Polo": 1.00, "T-Shirt": 1.02, "Hoodie": 0.94,
                         "Legging": 0.98, "Jacket": 0.92}
PRIORITY_CAPACITY_FACTOR = {"Low": 1.04, "Normal": 1.00, "High": 0.90}


def build_order_features(quantity, handover_days, smv, order_value, style, priority, profile):
    """Build matching features from quantity, days, SMV, value, style and priority."""
    quantity = float(quantity)
    handover_days = max(float(handover_days), 1.0)
    smv = float(smv)
    order_value = float(order_value)
    workload = quantity * smv
    daily_capacity = (
        profile["typical_workers"]
        * profile["shift_hours"]
        * 60
        * profile["capacity_efficiency"] / 100
        * profile["typical_shifts"]
    )
    return {
        "order_quantity": quantity,
        "handover_days": handover_days,
        "required_smv_total": smv,
        "order_value": order_value,
        "style_enc": STYLE_ENCODING[style],
        "priority_enc": PRIORITY_ENCODING[priority],
        "unit_value": order_value / quantity,
        "estimated_workload_min": workload,
        "estimated_workload_per_day": workload / handover_days,
        "capacity_ratio": (
            daily_capacity * handover_days / max(workload, 1)
            * STYLE_CAPACITY_FACTOR[style]
            * PRIORITY_CAPACITY_FACTOR[priority]
        ),
    }


def make_intervention_features(order_features, scenario, profile):
    """Append the factory-level and scenario features used by the N2 model."""
    row = {
        "scenario_enc": SCENARIO_ENCODING[scenario["scenario_type"]],
        "added_workers": float(scenario["added_workers"]),
        "overtime_hours": float(scenario["overtime_hours"]),
        "added_machines": float(scenario["added_machines"]),
        "outsourced_qty": float(scenario["outsourced_qty"]),
        "order_quantity": order_features["order_quantity"],
        "handover_days": order_features["handover_days"],
        "order_value": order_features["order_value"],
        "required_workload_min": order_features["estimated_workload_min"],
        "style_enc": order_features["style_enc"],
        "priority_enc": order_features["priority_enc"],
        "capacity_ratio": order_features["capacity_ratio"],
        "n_conflicts": profile["n_conflicts"],
        "avg_worker_eff": profile["avg_worker_eff"],
    }
    return row


LINE_GRADE_MIX = {"Jumper": 5, "A+": 4, "A": 4, "B": 3, "C": 1}
LINE_OPERATORS = sum(LINE_GRADE_MIX.values())
EFFICIENCY_TARGET = 0.70
FEASIBILITY_MODEL_TARGET = "order_status_acceptance_v2"
SHIFT_HOURS = 8
LINE_MODEL_FEATURES = [
    "order_quantity", "handover_days", "required_smv_total", "order_value",
    "style_enc", "priority_enc", "assigned_lines", "shifts_per_day",
    "line_capacity_coverage", "unit_value",
]


def make_line_features(quantity, days, smv, order_value, style, priority, lines, shifts,
                       shift_hours: float = SHIFT_HOURS):
    workload = max(float(quantity) * float(smv), 1.0)
    daily_line_capacity = (
        max(int(lines), 1) * LINE_OPERATORS * float(shift_hours) * 60
        * EFFICIENCY_TARGET * max(int(shifts), 1)
    )
    coverage = (
        daily_line_capacity * max(int(days), 1) / workload
        * STYLE_CAPACITY_FACTOR[style] * PRIORITY_CAPACITY_FACTOR[priority]
    )
    return {
        "order_quantity": float(quantity),
        "handover_days": float(days),
        "required_smv_total": float(smv),
        "order_value": float(order_value),
        "style_enc": float(STYLE_ENCODING[style]),
        "priority_enc": float(PRIORITY_ENCODING[priority]),
        "assigned_lines": float(lines),
        "shifts_per_day": float(shifts),
        "line_capacity_coverage": float(coverage),
        "unit_value": float(order_value) / max(float(quantity), 1.0),
    }


CAPACITY_MODEL_FEATURES = [
    "order_quantity", "handover_days", "required_smv_total", "style_enc",
    "shift_hours",
]


def make_capacity_features(quantity, handover_days, smv, order_value,
                           style, priority, lines, shifts, shift_hours):
    quantity = float(quantity)
    return {
        "order_quantity": quantity,
        "handover_days": float(handover_days),
        "required_smv_total": float(smv),
        "style_enc": float(STYLE_ENCODING[style]),
        "shift_hours": float(shift_hours),
    }
