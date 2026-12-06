"""Captum FeatureAblation explanations for the actual discrete planner."""
import torch
from captum.attr import FeatureAblation

from features import PRIORITY_ENCODING, STYLE_ENCODING


RAW_INPUTS = (
    "order_quantity",
    "handover_days",
    "required_smv_total",
    "order_value",
    "available_lines",
    "style",
    "priority",
)
STYLE_VALUES = {value: key for key, value in STYLE_ENCODING.items()}
PRIORITY_VALUES = {value: key for key, value in PRIORITY_ENCODING.items()}
GRADE_NAMES = ("Jumper", "A+", "A", "B", "C")


def _input_tensor(order):
    values = [
        float(order.order_quantity),
        float(order.handover_days),
        float(order.required_smv_total),
        float(order.order_value),
        float(order.available_lines),
        float(STYLE_ENCODING[order.style]),
        float(PRIORITY_ENCODING[order.priority]),
    ]
    return torch.tensor([values], dtype=torch.float64)


def _display(value):
    if isinstance(value, (int, float)) and float(value).is_integer():
        return str(int(value))
    return f"{value:g}" if isinstance(value, (int, float)) else str(value)


def plan_outputs(plan):
    chosen = plan["recommended"]
    by_shift = {item["shift"]: item for item in chosen["shift_summary"]}
    outputs = {
        "active_lines": float(chosen["lines"]),
        "line_shifts": float(chosen["line_shifts"]),
        "shifts_per_day": float(chosen["shifts"]),
        "shift_1_lines": float(by_shift.get("Shift 1", {}).get("line_count", 0)),
        "shift_2_lines": float(by_shift.get("Shift 2", {}).get("line_count", 0)),
    }
    outputs.update({f"grade_{grade}": float(chosen["grade_totals"][grade]) for grade in GRADE_NAMES})
    return outputs


class _PlannerReplay:
    """Memoize full planner evaluations shared by every explained target."""

    def __init__(self, submitted, reference, original_plan, evaluate_plan):
        self.submitted = submitted
        self.reference = reference
        self.evaluate_plan = evaluate_plan
        self.plans = {self._key(submitted): original_plan}

    @staticmethod
    def _key(order):
        return tuple(getattr(order, field) for field in RAW_INPUTS)

    def _decode(self, values):
        values = [float(value) for value in values]
        updates = dict(zip(RAW_INPUTS, values))
        updates["order_quantity"] = int(round(updates["order_quantity"]))
        updates["handover_days"] = int(round(updates["handover_days"]))
        updates["available_lines"] = int(round(updates["available_lines"]))
        updates["style"] = STYLE_VALUES[int(round(updates["style"]))]
        updates["priority"] = PRIORITY_VALUES[int(round(updates["priority"]))]
        return self.submitted.model_copy(update=updates)

    def plan_for(self, order):
        key = self._key(order)
        if key not in self.plans:
            self.plans[key] = self.evaluate_plan(order)
        return self.plans[key]

    def outputs(self, values):
        rows = []
        for row in values.detach().cpu().numpy():
            order = self._decode(row)
            rows.append(list(plan_outputs(self.plan_for(order)).values()))
        return torch.tensor(rows, dtype=values.dtype, device=values.device)


def _target_explanation(target, label, unit, original, effects, wording):
    changed = [row for row in effects if abs(row["signed_effect"]) >= 1e-9]
    sentences = []
    if not changed:
        sentences.append(
            f"All {len(effects)} tested reference-value replacements preserve {label}; "
            f"each independently recalculated planner output remains {_display(original)} {unit}."
        )
    else:
        strongest = max(changed, key=lambda row: abs(row["signed_effect"]))
        sentences.append(wording["planner_effect"].format(
            target=label,
            input=strongest["label"],
            submitted=_display(strongest["submitted_value"]),
            reference=_display(strongest["reference_value"]),
            original=_display(original),
            recalculated=_display(strongest["recalculated_output"]),
            effect=f"{strongest['signed_effect']:+g}",
            unit=unit,
        ))
        for row in changed:
            if row is strongest:
                continue
            sentences.append(wording["planner_effect"].format(
                target=label,
                input=row["label"],
                submitted=_display(row["submitted_value"]),
                reference=_display(row["reference_value"]),
                original=_display(original),
                recalculated=_display(row["recalculated_output"]),
                effect=f"{row['signed_effect']:+g}",
                unit=unit,
            ))
    return {
        "target": target,
        "label": label,
        "unit": unit,
        "original_value": original,
        "all_replacements_preserve_output": not changed,
        "effects": effects,
        "sentences": sentences,
    }


def _explain_targets(order, reference, replay, targets, labels, units, wording):
    submitted_tensor = _input_tensor(order)
    reference_tensor = _input_tensor(reference)
    original_outputs = plan_outputs(replay.plan_for(order))
    output_names = list(original_outputs)
    target_effects = []

    for target in targets:
        output_index = output_names.index(target)
        feature_ablation = FeatureAblation(lambda values, index=output_index: replay.outputs(values)[:, index])
        attribution = feature_ablation.attribute(
            submitted_tensor,
            baselines=reference_tensor,
            perturbations_per_eval=len(RAW_INPUTS),
        ).detach().cpu().numpy()[0]
        original = original_outputs[target]
        effects = []
        for index, field in enumerate(RAW_INPUTS):
            reference_value = getattr(reference, field)
            submitted_value = getattr(order, field)
            ablated_order = order.model_copy(update={field: reference_value})
            recalculated = plan_outputs(replay.plan_for(ablated_order))[target]
            observed_effect = original - recalculated
            effects.append({
                "input": field,
                "label": wording["labels"].get(field, field),
                "submitted_value": submitted_value,
                "reference_value": reference_value,
                "recalculated_output": recalculated,
                "signed_effect": observed_effect,
                "captum_attribution": float(attribution[index]),
                "fidelity_error": abs(observed_effect - float(attribution[index])),
            })
        target_effects.append(_target_explanation(
            target, labels[target], units[target], original, effects, wording
        ))
    return target_effects


def explain_plan(order, plan, one_day_alternative, alternative_days, rate_trace, text, reference, evaluate_plan):
    replay = _PlannerReplay(order, reference, plan, evaluate_plan)
    chosen = plan["recommended"]
    alternative = replay.plan_for(one_day_alternative)
    alternative_chosen = alternative["recommended"]
    target = plan["daily_target"]
    count = chosen["line_shifts"]
    lines = chosen["lines"]
    rate = chosen["basis_daily_output"] / count
    max_groups = plan["max_line_shifts"]
    lean, buffered, _ = plan["plans"]
    if buffered["meets_target"]:
        rule = "buffered"
    elif lean["meets_target"]:
        rule = "median"
    else:
        rule = "shortage"
    margin = chosen["basis_daily_output"] - target
    fewer_output = (count - 1) * rate
    assignment_by_shift = {item["shift"]: item for item in chosen["shift_summary"]}

    line_target_effects = _explain_targets(
        order, reference, replay, ["active_lines", "line_shifts"],
        {"active_lines": "active physical lines", "line_shifts": "staffed line-shifts per day"},
        {"active_lines": "lines", "line_shifts": "line-shifts/day"}, text,
    )
    shift_target_effects = _explain_targets(
        order, reference, replay, ["shifts_per_day", "shift_1_lines", "shift_2_lines"],
        {"shifts_per_day": "operating shifts per day", "shift_1_lines": "lines assigned to Shift 1",
         "shift_2_lines": "lines assigned to Shift 2"},
        {"shifts_per_day": "shifts/day", "shift_1_lines": "lines", "shift_2_lines": "lines"}, text,
    )
    grade_targets = [f"grade_{grade}" for grade in GRADE_NAMES]
    grade_target_effects = _explain_targets(
        order, reference, replay, grade_targets,
        {f"grade_{grade}": f"daily {grade} staffing slots" for grade in GRADE_NAMES},
        {f"grade_{grade}": "staffing slots/day" for grade in GRADE_NAMES}, text,
    )

    line_sentences = [
        text["demand"].format(quantity=order.order_quantity, days=order.handover_days, target=target),
        rate_trace["sentence"],
        text[rule].format(lines=lines, count=count, required=chosen["line_shifts_required"],
            maximum=max_groups, low=buffered["basis_daily_output"], target=target,
            expected=lean["basis_daily_output"], margin=abs(margin)),
        text["one_less"].format(count=count - 1, output=fewer_output,
                               gap=max(0, target - fewer_output)),
        text["replan"].format(days=alternative_days, target=alternative["daily_target"],
            count=alternative_chosen["line_shifts"], lines=alternative_chosen["lines"],
            name=alternative_chosen["name"]),
    ]
    reduced_lines = lines - 1
    reduced_capacity = reduced_lines * plan["factory_shifts_per_day"] * rate
    line_sentences.append(text["physical_line"].format(
        lines=reduced_lines, output=reduced_capacity,
        outcome=text["still_fits"] if reduced_capacity >= target else text["falls_short"],
        margin=abs(reduced_capacity - target),
    ))
    line_sentences.extend(sentence for item in line_target_effects for sentence in item["sentences"])

    one_shift_output = plan["available_lines"] * rate
    shift_sentences = [text["two_shifts" if chosen["shifts"] > 1 else "one_shift"].format(
        count=count, lines=plan["available_lines"], output=one_shift_output, target=target,
        second=count - min(count, plan["available_lines"])),
    ]
    for shift_number in (1, 2):
        summary = assignment_by_shift.get(f"Shift {shift_number}")
        if summary is None:
            shift_sentences.append(f"Shift {shift_number} is inactive and has 0 staffed lines.")
        else:
            shift_sentences.append(text["shift_detail"].format(**summary))
    schedule = chosen["daily_schedule"]
    shift_sentences.append(text["targets"].format(
        quantity=order.order_quantity, days=order.handover_days,
        total=schedule[-1]["cumulative_target"],
    ))
    shift_sentences.extend(sentence for item in shift_target_effects for sentence in item["sentences"])

    mix = chosen["grade_mix_per_line_shift"]
    grades = [{
        "grade": grade,
        "per_line_shift": per_group,
        "required": chosen["grade_totals"][grade],
        "alternative_required": alternative_chosen["grade_totals"][grade],
        "change": alternative_chosen["grade_totals"][grade] - chosen["grade_totals"][grade],
    } for grade, per_group in mix.items()]
    grade_sentences = [
        text["grade"].format(count=count, staff=chosen["required_operators"],
            mix=", ".join(f"{value} {grade}" for grade, value in mix.items()),
            totals=", ".join(f"{row['required']} {row['grade']}" for row in grades)),
        text["grade_changed" if count != alternative_chosen["line_shifts"] else "grade_same"].format(
            days=alternative_days, count=alternative_chosen["line_shifts"],
            changes=", ".join(f"{row['change']:+d} {row['grade']}" for row in grades)),
        text["grade_policy"],
    ]
    grade_sentences.extend(sentence for item in grade_target_effects for sentence in item["sentences"])

    reference_inputs = reference.model_dump()
    captum_metadata = {
        "algorithm": "captum.attr.FeatureAblation",
        "captum_version": __import__("captum").__version__,
        "reference_inputs": reference_inputs,
        "ablation_scope": "Each of the seven raw order inputs is independently replaced by its reference value; the complete planner is rerun.",
        "planner_evaluations_cached": len(replay.plans),
    }
    return {
        "recommended_lines": {
            "method": "Captum FeatureAblation on raw inputs, with actual planner replays",
            **captum_metadata,
            "rule": rule,
            "active_lines": lines,
            "line_shifts": count,
            "basis_rate": rate,
            "margin_pieces": margin,
            "one_fewer_active_line": {"lines": reduced_lines, "both_shifts_capacity": reduced_capacity,
                                      "margin_pieces": reduced_capacity - target},
            "one_fewer_line_shift_output": fewer_output,
            "rate_explanation": rate_trace,
            "deadline_counterfactual": {
                "days": alternative_days,
                "daily_target": alternative["daily_target"],
                "active_lines": alternative_chosen["lines"],
                "line_shifts": alternative_chosen["line_shifts"],
                "shifts": alternative_chosen["shifts"],
                "decision": alternative["decision"],
                "source": alternative["capacity_source"],
            },
            "target_effects": line_target_effects,
            "sentences": line_sentences,
        },
        "shift_plan": {
            "method": "Captum FeatureAblation on raw inputs, with actual planner replays",
            **captum_metadata,
            "selected_shifts": chosen["shifts"],
            "shift_assignments": [
                {"shift": f"Shift {number}", "active": f"Shift {number}" in assignment_by_shift,
                 "lines": assignment_by_shift.get(f"Shift {number}", {}).get("lines", []),
                 "line_count": assignment_by_shift.get(f"Shift {number}", {}).get("line_count", 0)}
                for number in (1, 2)
            ],
            "one_shift_capacity_on_plan_basis": one_shift_output,
            "one_shift_margin": one_shift_output - target,
            "target_effects": shift_target_effects,
            "sentences": shift_sentences,
        },
        "grade_combination": {
            "method": "Captum FeatureAblation on raw inputs, with actual planner replays",
            **captum_metadata,
            "basis": "required staffing slots per day",
            "grade_mix_policy": dict(mix),
            "grades": grades,
            "alternative_days": alternative_days,
            "target_effects": grade_target_effects,
            "sentences": grade_sentences,
        },
    }
