"""Compare production allocations under planner-entered capacity and cost limits."""
import math

from capacity import project_output
from features import LINE_GRADE_MIX

STATUS_ORDER = {"buffered": 0, "median_only": 1, "shortfall": 2}
OPTION_LABELS = {
    "capacity": "Add capacity within the current deadline",
    "deadline": "Extend the deadline within current capacity",
    "combined": "Extend the deadline and add capacity",
}


def _allocation(order, rates, days, lines_per_shift, line_shifts):
    shift_one = min(lines_per_shift, line_shifts)
    shift_two = line_shifts - shift_one
    daily_target = math.ceil(order.order_quantity / days)
    median = rates["rate_median"] * line_shifts
    lower = rates["rate_low"] * line_shifts
    projection = project_output(order.order_quantity, days, lower, median)
    if projection["lower_shortfall_by_handover"] == 0:
        status = "buffered"
    elif projection["expected_shortfall_by_handover"] == 0:
        status = "median_only"
    else:
        status = "shortfall"
    return {
        "handover_days": days,
        "extra_days": days - order.handover_days,
        "lines": shift_one,
        "shifts": int(shift_one > 0) + int(shift_two > 0),
        "lines_by_shift": [shift_one, shift_two],
        "line_shifts": line_shifts,
        "total_line_shifts": days * line_shifts,
        "daily_target": daily_target,
        "expected_daily_output": median,
        "lower_daily_output": lower,
        "expected_rate": rates["rate_median"],
        "lower_rate": rates["rate_low"],
        "grade_totals": {grade: slots * line_shifts for grade, slots in LINE_GRADE_MIX.items()},
        "status": status,
        "capacity_source": rates["capacity_source"],
        "outside_capacity_range": rates["outside_capacity_range"],
        **projection,
    }


def _price(option, current, constraints):
    extra_line_shifts = max(0, option["total_line_shifts"] - current["total_line_shifts"])
    quantities_and_rates = [
        ("Extra line-shifts", extra_line_shifts, constraints.cost_per_extra_line_shift),
        ("Extended days", option["extra_days"], constraints.cost_per_extended_day),
    ]
    components = [
        {"label": label, "quantity": quantity, "unit_rate": rate,
         "amount": round(quantity * rate, 2) if rate is not None else None}
        for label, quantity, rate in quantities_and_rates if quantity > 0
    ]
    option["additional_line_shifts"] = extra_line_shifts
    option["cost_components"] = components
    option["incremental_cost"] = (
        None if any(component["amount"] is None for component in components)
        else round(sum(component["amount"] for component in components), 2)
    )
    return option


def _describe(option, current):
    sentences = [
        f"Daily output uses {option['line_shifts']:,} line-shifts multiplied by "
        f"{option['expected_rate']:,.2f} expected or {option['lower_rate']:,.2f} lower pieces per line-shift."
    ]
    if option["status"] == "shortfall":
        sentences.append(
            f"It leaves an expected shortfall of {option['expected_shortfall_by_handover']:,} pieces at handover."
        )
    elif option["status"] == "median_only":
        sentences.append(
            f"The order fits at the median forecast. The lower estimate leaves "
            f"{option['lower_shortfall_by_handover']:,} pieces outstanding at handover."
        )
    else:
        sentences.append("Both the median and lower estimates cover the order by handover.")
    if option["id"] != "current":
        difference = current["expected_shortfall_by_handover"] - option["expected_shortfall_by_handover"]
        if difference:
            direction = "fewer" if difference > 0 else "more"
            sentences.append(f"The expected shortfall is {abs(difference):,} pieces {direction} than the current plan.")
    return {**option, "explanation": " ".join(sentences)}


def compare_capacity_options(order, constraints, get_rates):
    grade_slots = constraints.grade_slots.model_dump(by_alias=True) if constraints.grade_slots is not None else None
    physical_limit = constraints.max_lines * constraints.max_shifts
    grade_limit = min(grade_slots[key] // slots for key, slots in LINE_GRADE_MIX.items()) if grade_slots else physical_limit
    line_shift_limit = min(physical_limit, grade_limit)
    limiting_grades = [
        grade for grade, slots in LINE_GRADE_MIX.items()
        if grade_slots is not None and grade_limit <= physical_limit and grade_slots[grade] // slots == grade_limit
    ]
    current_lines = min(order.available_lines, constraints.max_lines)
    current_limit = min(current_lines * constraints.max_shifts, line_shift_limit)
    current_rates = get_rates(order)
    current_target = math.ceil(order.order_quantity / order.handover_days)
    buffered = math.ceil(current_target / current_rates["rate_low"])
    median = math.ceil(current_target / current_rates["rate_median"])
    current_count = buffered if buffered <= current_limit else min(median, current_limit)
    current = _allocation(order, current_rates, order.handover_days, current_lines, current_count)
    _price(current, current, constraints)
    current.update(id="current", label="Current resources within entered constraints")

    price_complete = (constraints.cost_per_extra_line_shift is not None
                      and (constraints.extra_handover_days == 0 or constraints.cost_per_extended_day is not None))

    def rank(option):
        return (
            STATUS_ORDER[option["status"]],
            option["expected_shortfall_by_handover"],
            option["incremental_cost"] if price_complete else 0,
            option["extra_days"],
            option["total_line_shifts"],
            option["shifts"],
            option["lines"],
        )

    best_by_option = {}
    for extra_days in range(constraints.extra_handover_days + 1):
        days = order.handover_days + extra_days
        rates = (get_rates(order.model_copy(update={"handover_days": days})) if extra_days else current_rates)
        for count in range(1, line_shift_limit + 1):
            if not extra_days and count <= current_count:
                continue
            if extra_days and count <= current_limit:
                kind = "deadline"
                lines_per_shift = current_lines
            else:
                kind = "combined" if extra_days else "capacity"
                lines_per_shift = constraints.max_lines
            option = _price(_allocation(order, rates, days, lines_per_shift, count), current, constraints)
            if kind not in best_by_option or rank(option) < rank(best_by_option[kind]):
                best_by_option[kind] = {**option, "id": kind, "label": OPTION_LABELS[kind]}

    alternatives = sorted(best_by_option.values(), key=rank)
    best = min([current, *alternatives], key=rank)
    return {
        "current": _describe(current, current),
        "alternatives": [_describe(option, current) for option in alternatives],
        "preferred_id": best["id"],
        "constraints": constraints.model_dump(by_alias=True),
        "max_staffable_line_shifts": line_shift_limit,
        "limiting_grades": limiting_grades,
        "ranking_uses_cost": price_complete,
    }
