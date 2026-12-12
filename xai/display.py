"""Short UI explanations derived only from an assessment's existing evidence.

This layer never scores a model, changes a plan, or fills missing evidence with
sample values. Each explanation can be omitted independently.
"""
import math
from collections.abc import Mapping

from features import FEASIBILITY_MODEL_TARGET, LINE_GRADE_MIX


INPUT_LABELS = {
    "order_quantity": ("order quantity", "pieces", "order_quantity"),
    "handover_days": ("handover time", "days", "handover_days"),
    "required_smv_total": ("SMV", "minutes per piece", "estimated_smv"),
    "order_value": ("order value", "LKR", "estimated_order_value"),
    "available_lines": ("available lines", "lines", None),
    "style": ("garment style", "", "style"),
    "priority": ("order priority", "", "priority"),
}


def _mapping(value):
    return value if isinstance(value, Mapping) else {}


def _number(value, minimum=0):
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(value) and value >= minimum)


def _integer(value, minimum=0):
    return _number(value, minimum) and int(value) == value


def _close(left, right):
    return _number(left) and _number(right) and math.isclose(left, right, rel_tol=1e-9, abs_tol=1e-8)


def _fmt(value):
    return f"{value:,.2f}".rstrip("0").rstrip(".")


def _input_value(value, unit):
    if unit == "LKR":
        return f"LKR {_fmt(value)}"
    return f"{_fmt(value)} {unit}" if unit else str(value)


def _acceptance(result):
    model = _mapping(result.get("n1_analysis"))
    evidence = _mapping(_mapping(result.get("xai")).get("predicted_probability"))
    original = model.get("probability")
    if (model.get("available") is not True or model.get("target") != FEASIBILITY_MODEL_TARGET
            or model.get("decision") not in ("Accept", "Reject")
            or not _number(original) or original > 1):
        return None
    rows = evidence.get("one_input_contrasts")
    if not isinstance(rows, list):
        return None
    valid = []
    for candidate in rows:
        row = _mapping(candidate)
        field = row.get("input")
        comparison = row.get("comparison_probability")
        submitted = row.get("submitted_value", row.get("observed"))
        reference = row.get("reference_value", row.get("comparison"))
        if (field not in INPUT_LABELS or not _number(comparison) or comparison > 1
                or not _close(original, row.get("submitted_probability"))
                or submitted is None or reference is None or submitted == reference):
            continue
        label, unit, result_key = INPUT_LABELS[field]
        if unit and (not _number(submitted) or not _number(reference)):
            continue
        if not unit and (not isinstance(submitted, str) or not isinstance(reference, str)):
            continue
        actual = (_mapping(result.get("production_plan")).get("available_lines")
                  if field == "available_lines" else result.get(result_key))
        if actual is None or submitted != actual:
            continue
        valid.append((abs(comparison - original), label, unit, submitted, reference, comparison))
    if not valid:
        return None
    _, label, unit, submitted, reference, comparison = max(valid, key=lambda item: item[0])
    delta = 100 * (comparison - original)  # Do not use effect_pp, whose sign is reversed.
    if delta == 0:
        change = f"leaves the acceptance probability unchanged at {original:.2%}"
    else:
        direction = "raises" if delta > 0 else "lowers"
        magnitude = f"{abs(delta):.2f}" if abs(delta) >= 0.005 else "less than 0.01"
        change = (f"{direction} the acceptance probability from {original:.2%} to {comparison:.2%} "
                  f"by {magnitude} percentage points")
    return (f"Changing only {label} from {_input_value(submitted, unit)} to "
            f"{_input_value(reference, unit)} {change}. "
            f"The submitted order's model outcome is {model['decision']}.")


def _capacity_basis(result):
    plan = _mapping(result.get("production_plan"))
    chosen = _mapping(plan.get("recommended"))
    count, output, target = (chosen.get("line_shifts"), chosen.get("basis_daily_output"),
                             plan.get("daily_target"))
    if not (_integer(count, 1) and _number(output, 1e-12) and _number(target, 1e-12)):
        return None
    rate = output / count
    # The planner stores all three candidates; select the branch it actually chose.
    alternatives = plan.get("plans")
    if not isinstance(alternatives, list) or len(alternatives) != 3:
        return None
    lean, buffered, maximum = map(_mapping, alternatives)
    if buffered.get("meets_target") is True:
        expected, rule, rate_key = buffered, "conservative", "rate_low"
    elif lean.get("meets_target") is True:
        expected, rule, rate_key = lean, "expected", "rate_median"
    elif buffered.get("meets_target") is False and lean.get("meets_target") is False:
        expected, rule, rate_key = maximum, "shortfall", "rate_median"
    else:
        return None
    if (expected.get("line_shifts") != count or not _close(expected.get("basis_daily_output"), output)
            or not _close(rate, plan.get(rate_key))
            or chosen.get("meets_target") != (output >= target)):
        return None
    return plan, chosen, count, rate, output, target, rule


def _capacity(result):
    basis = _capacity_basis(result)
    if basis is None:
        return None
    plan, chosen, count, rate, output, target, rule = basis
    if rule == "shortfall":
        if count != plan.get("max_line_shifts") or output >= target:
            return None
        text = (f"The planner uses all {count} available line-shifts at the expected rate of "
                f"{_fmt(rate)} pieces per line-shift, producing {_fmt(output)} pieces/day against "
                f"the {_fmt(target)}-piece daily target, a shortfall of {_fmt(target - output)} pieces/day.")
    else:
        text = (f"The planner chose {count} line-shifts at the {rule} rate of {_fmt(rate)} pieces "
                f"per line-shift to provide {_fmt(output)} pieces/day against the {_fmt(target)}-piece daily target")
        if rule == "expected":
            text += "; the conservative plan cannot cover that target"
        text += "."
    evidence = _mapping(_mapping(result.get("xai")).get("recommended_lines"))
    fewer = evidence.get("one_fewer_line_shift_output")
    if (evidence.get("line_shifts") == count and _close(evidence.get("basis_rate"), rate)
            and _close(fewer, (count - 1) * rate)):
        text += f" One fewer line-shift would provide {_fmt(fewer)} pieces/day at the same rate."
    return text


def _shifts(result):
    basis = _capacity_basis(result)
    if basis is None:
        return None
    plan, chosen, count, rate, _, target, rule = basis
    available, shifts = plan.get("available_lines"), chosen.get("shifts")
    rows = chosen.get("shift_summary")
    if not (_integer(available, 1) and shifts in (1, 2) and isinstance(rows, list)):
        return None
    allocation = {row.get("shift"): row.get("line_count") for row in rows if isinstance(row, Mapping)}
    first, second = allocation.get("Shift 1", 0), allocation.get("Shift 2", 0)
    if (len(allocation) != len(rows) or set(allocation) - {"Shift 1", "Shift 2"}
            or not _integer(first, 1) or not _integer(second)
            or first > available or second > available or first + second != count
            or shifts != (1 if second == 0 else 2)):
        return None
    one_shift = available * rate
    rate_label = "conservative" if rule == "conservative" else "expected"
    if shifts == 1:
        if one_shift < target:
            return None
        return (f"One shift is enough: all {available} available lines could produce {_fmt(one_shift)} "
                f"pieces against the {_fmt(target)}-piece daily target at the selected {rate_label} rate. "
                f"The recommendation staffs {first} lines in Shift 1 and 0 in inactive Shift 2.")
    if one_shift >= target or first != available:
        return None
    return (f"Two shifts are used because one full shift on {available} available lines provides "
            f"{_fmt(one_shift)} pieces at the selected {rate_label} rate, below the {_fmt(target)}-piece daily target. "
            f"Shift 1 uses {first} lines and Shift 2 uses {second} lines.")


def _grade_mix(result):
    chosen = _mapping(_mapping(result.get("production_plan")).get("recommended"))
    mix, totals = _mapping(chosen.get("grade_mix_per_line_shift")), _mapping(chosen.get("grade_totals"))
    count, total = chosen.get("line_shifts"), chosen.get("required_operators")
    if (not mix or set(mix) != set(totals) or not _integer(count, 1)
            or not all(_integer(value) and _integer(totals[grade]) and totals[grade] == value * count
                       for grade, value in mix.items()) or sum(totals.values()) != total):
        return None
    # Only call it fixed policy when it agrees with the policy used by this planner.
    if dict(mix) != LINE_GRADE_MIX:
        return None
    requirements = ", ".join(f"{value} {grade}" for grade, value in mix.items())
    return (f"The fixed factory rule requires {requirements} slots per line-shift; multiplying by "
            f"{count} line-shifts gives {total} required staffing slots per day. "
            "These are grade requirements; employee assignments are handled separately.")


def _schedule(result):
    plan = _mapping(result.get("production_plan"))
    chosen = _mapping(plan.get("recommended"))
    rows, projection = chosen.get("daily_schedule"), _mapping(chosen.get("projection"))
    quantity, days, count = result.get("order_quantity"), result.get("handover_days"), chosen.get("line_shifts")
    rate, daily = plan.get("rate_median"), chosen.get("daily_output")
    expected = projection.get("expected_pieces_by_handover")
    if (not isinstance(rows, list) or not rows or not _integer(quantity, 1)
            or not _integer(days, 1) or not _integer(count, 1) or not _number(rate, 1e-12)
            or not _close(daily, rate * count) or not _integer(expected)
            or expected != min(quantity, math.floor(daily * days))):
        return None
    if not all(isinstance(row, Mapping) and _integer(row.get("day"), 1)
               and _integer(row.get("target_pieces")) and _integer(row.get("expected_pieces"))
               for row in rows):
        return None
    if (set(row["day"] for row in rows) != set(range(1, days + 1))
            or sum(row["target_pieces"] for row in rows) != quantity
            or sum(row["expected_pieces"] for row in rows) != expected
            or rows[-1].get("cumulative_target") != quantity
            or rows[-1].get("cumulative_expected") != expected):
        return None
    return (f"The schedule divides the {quantity:,}-piece target across {days} days and {count} daily "
            "line-shifts, giving whole-piece remainders to earlier days and line-shifts. "
            f"Separately, the forecast accumulates {_fmt(rate)} expected pieces per staffed line-shift, "
            f"rounds cumulative output down to whole pieces and caps it at the order quantity, "
            f"giving {expected:,} forecast pieces by handover.")


def _intervention_costs(result):
    analysis = _mapping(result.get("n2_analysis"))
    options = analysis.get("options")
    if analysis.get("available") is not True or not isinstance(options, list):
        return None
    valid = [row for row in options if isinstance(row, Mapping)
             and isinstance(row.get("scenario_type"), str) and row["scenario_type"]
             and isinstance(row.get("label"), str) and row["label"]
             and row.get("cost_available", True)
             and _number(row.get("estimated_cost"))]
    baseline = next((row for row in valid if row["scenario_type"] == "Current"), None)
    added = [row for row in valid if row["scenario_type"] != "Current"]
    if baseline is None or not added:
        return None
    cheapest = min(added, key=lambda row: row["estimated_cost"])
    difference = cheapest["estimated_cost"] - baseline["estimated_cost"]
    relation = (f"LKR {_fmt(abs(difference))} {'more' if difference > 0 else 'less'} than baseline"
                if difference else "the same estimated cost as baseline")
    subject = ("In this generated-data demonstration, the current-resources baseline"
               if analysis.get("data_source") == "generated_sample_records" else "The current-resources baseline")
    return (f"{subject} has an estimated incremental intervention cost of "
            f"LKR {_fmt(baseline['estimated_cost'])}. "
            f"{cheapest['label']} is the lowest-cost added option returned for this order at an estimated "
            f"LKR {_fmt(cheapest['estimated_cost'])}, {relation}.")


def build_display_explanations(result):
    """Return only supported short explanations, leaving the supplied result intact."""
    result = _mapping(result)
    explanations = {}
    for key, explain in (
        ("acceptance", _acceptance), ("capacity", _capacity), ("shifts", _shifts),
        ("grade_mix", _grade_mix), ("schedule", _schedule), ("intervention_costs", _intervention_costs),
    ):
        sentence = explain(result)
        if sentence:
            explanations[key] = sentence
    return explanations
