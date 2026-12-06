"""Line/shift planning with packaged style benchmarks."""
import math

import numpy as np
import pandas as pd

from features import LINE_GRADE_MIX as POSTER_GRADE_MIX, LINE_OPERATORS as POSTER_OPERATORS_PER_LINE, make_capacity_features

FACTORY_SHIFTS_PER_DAY = 2
REFERENCE_SHIFT_HOURS = 8.0

def _make_groups(line_shifts, available_lines):
    return [
        {
            "line": index % available_lines + 1,
            "shift": f"Shift {index // available_lines + 1}",
            "line_shift_no": index + 1,
        }
        for index in range(line_shifts)
    ]


def estimate_capacity_rates(reference, style, smv, shift_hours, capacity_model, feature_row):
    """Estimate whole-factory pooled output per staffed line-shift."""
    benchmark = reference["styles"][style]
    low_rate, median_rate, high_rate = [
        value * (shift_hours / REFERENCE_SHIFT_HOURS) / smv for value in benchmark["minutes"]
    ]
    features = pd.DataFrame([feature_row], columns=capacity_model["features"])
    feature_ranges = capacity_model.get("feature_ranges", {})
    out_of_range = [
        feature for feature in features.columns
        if feature in feature_ranges and not (
            feature_ranges[feature][0] <= float(features.iloc[0][feature]) <= feature_ranges[feature][1]
        )
    ]
    if out_of_range:
        capacity_source = "Historical benchmark estimate (outside model training range)"
        capacity_input_note = (
            "The production model was not used because one or more order inputs fall outside its training range. "
            "The displayed output range uses the packaged completed-order benchmark for the selected style "
            "(or the pooled benchmark when there are fewer than 30 records)."
        )
    else:
        predicted_minutes = float(capacity_model["model"].predict(features)[0])
        residuals = capacity_model["residual_quantiles"]
        bounds = capacity_model.get("style_target_bounds", {}).get(style)
        if bounds:
            minimum, maximum = bounds["p05"], bounds["p95"]
        else:
            minimum, maximum = reference["global_bounds"]
        minutes_range = [
            float(np.clip(predicted_minutes + residuals[key], minimum, maximum))
            for key in ("p10", "p50", "p90")
        ]
        low_rate, median_rate, high_rate = [
            value * (shift_hours / REFERENCE_SHIFT_HOURS) / smv
            for value in minutes_range
        ]
        capacity_source = "Production model estimate"
        capacity_input_note = "Inputs are within the production model's training range."
    return {
        "capacity_source": capacity_source,
        "capacity_input_note": capacity_input_note,
        "outside_capacity_range": out_of_range,
        "rate_low": low_rate,
        "rate_median": median_rate,
        "rate_high": high_rate,
    }


def project_output(quantity, days, lower_daily, expected_daily):
    """Project whole pieces through handover under a constant daily allocation."""
    expected = min(quantity, math.floor(expected_daily * days))
    lower = min(quantity, math.floor(lower_daily * days))
    return {
        "expected_pieces_by_handover": expected,
        "lower_pieces_by_handover": lower,
        "expected_shortfall_by_handover": quantity - expected,
        "lower_shortfall_by_handover": quantity - lower,
        "expected_completion_days": math.ceil(quantity / expected_daily) if expected_daily > 0 else None,
        "lower_completion_days": math.ceil(quantity / lower_daily) if lower_daily > 0 else None,
    }


def build_capacity_plan(reference, quantity, handover_days, smv,
                        style, available_lines, max_shifts, shift_hours,
                        order_value=1.0, priority="Normal", capacity_model=None, schedule=True):
    """Plan aggregate line-shift capacity; never imply a live worker roster."""
    benchmark = reference["styles"][style]
    capacity = estimate_capacity_rates(reference, style, smv, shift_hours, capacity_model,
        make_capacity_features(quantity, handover_days, smv, order_value, style, priority,
                               available_lines, max_shifts, shift_hours))
    low_rate = capacity["rate_low"]
    median_rate = capacity["rate_median"]
    high_rate = capacity["rate_high"]
    daily_target = math.ceil(quantity / handover_days)
    max_line_shifts = int(available_lines * max_shifts)
    shift_scenarios = [
        {
            "name": "One shift operating" if shift_count == 1 else "Both shifts operating",
            "active_shifts": shift_count,
            "lines": available_lines,
            "line_shifts": available_lines * shift_count,
            "required_operators": available_lines * shift_count * POSTER_OPERATORS_PER_LINE,
            "lower_output": low_rate * available_lines * shift_count,
            "expected_output": median_rate * available_lines * shift_count,
            "upper_output": high_rate * available_lines * shift_count,
            "target_output": daily_target,
        }
        for shift_count in range(1, max_shifts + 1)
    ]

    def make_plan(name, rate_basis, conservative=False, use_all=False):
        rate = low_rate if conservative else median_rate
        needed = math.ceil(daily_target / rate)
        count = max_line_shifts if use_all else min(needed, max_line_shifts)
        count = max(1, count)
        low = low_rate * count
        expected = median_rate * count
        high = high_rate * count
        basis_output = rate * count
        groups = _make_groups(count, available_lines)
        line_target = daily_target / count
        for group in groups:
            group.update({
                "grade_requirements": dict(POSTER_GRADE_MIX),
                "required_operators": POSTER_OPERATORS_PER_LINE,
                "target_pieces_per_day": line_target,
                "lower_pieces_per_day": low_rate,
                "expected_pieces_per_day": median_rate,
                "upper_pieces_per_day": high_rate,
            })
        grade_totals = {
            grade: workers * count
            for grade, workers in POSTER_GRADE_MIX.items()
        }
        shift_summary = []
        for shift_name in dict.fromkeys(group["shift"] for group in groups):
            shift_groups = [group for group in groups if group["shift"] == shift_name]
            shift_summary.append({
                "shift": shift_name,
                "lines": [group["line"] for group in shift_groups],
                "line_count": len(shift_groups),
                "required_operators": len(shift_groups) * POSTER_OPERATORS_PER_LINE,
                "target_pieces_per_day": line_target * len(shift_groups),
                "lower_pieces_per_day": low_rate * len(shift_groups),
                "expected_pieces_per_day": median_rate * len(shift_groups),
                "upper_pieces_per_day": high_rate * len(shift_groups),
            })

        # Turn the aggregate capacity recommendation into a usable daily
        # production target. Allocate whole pieces evenly across active
        # line-shifts, then roll those allocations up by shift. This is a
        # target schedule, not a claim that every line has identical measured
        # performance (the source data has no line-level output history).
        daily_schedule = []
        cumulative_target = cumulative_expected = staffed_line_shifts = 0
        projection = project_output(quantity, handover_days, low, expected)
        base_day_target, extra_day_targets = divmod(quantity, handover_days)
        scheduled_days = range(1, handover_days + 1) if schedule else ()
        for day_number in scheduled_days:
            day_quantity = base_day_target + (1 if day_number <= extra_day_targets else 0)
            base_line_target, extra_line_targets = divmod(day_quantity, count)
            for shift in shift_summary:
                line_count = shift["line_count"]
                extra_pieces = min(extra_line_targets, line_count)
                extra_line_targets -= extra_pieces
                shift_target = base_line_target * line_count + extra_pieces
                cumulative_target += shift_target
                staffed_line_shifts += line_count
                day_complete = shift is shift_summary[-1]
                expected_pieces = min(quantity, math.floor(expected * day_number if day_complete
                                                            else median_rate * staffed_line_shifts))
                daily_schedule.append({
                    "day": day_number,
                    "shift": shift["shift"],
                    "lines": shift["lines"],
                    "line_count": line_count,
                    "required_operators": shift["required_operators"],
                    "target_pieces": shift_target,
                    "cumulative_target": cumulative_target,
                    "expected_pieces": max(0, expected_pieces - cumulative_expected),
                    "cumulative_expected": max(cumulative_expected, expected_pieces),
                })
                cumulative_expected = max(cumulative_expected, expected_pieces)
        return {
            "name": name,
            "basis": rate_basis,
            "line_shifts": count,
            "line_shifts_required": needed,
            "line_shift_gap": max(0, needed - count),
            "groups": groups,
            "shift_summary": shift_summary,
            "daily_schedule": daily_schedule,
            "scheduled_order_quantity": quantity,
            "lines": min(available_lines, count),
            "shifts": int(math.ceil(count / max(available_lines, 1))),
            "daily_output_low": low,
            "daily_output": expected,
            "daily_output_high": high,
            "basis_daily_output": basis_output,
            "estimated_days": projection["expected_completion_days"],
            "conservative_days": projection["lower_completion_days"],
            "projection": projection,
            "meets_target": basis_output >= daily_target,
            "capacity_ratio": basis_output / max(daily_target, 1),
            "daily_target": daily_target,
            "operators_per_line_shift": POSTER_OPERATORS_PER_LINE,
            "required_operators": POSTER_OPERATORS_PER_LINE * count,
            "grade_mix_per_line_shift": dict(POSTER_GRADE_MIX),
            "grade_totals": grade_totals,
        }

    forecast_basis = (
        "Model expected output per line-shift"
        if not capacity["outside_capacity_range"] else "Historical benchmark median per line-shift"
    )
    low_basis = (
        "Model lower-range output per line-shift"
        if not capacity["outside_capacity_range"] else "Historical benchmark lower range"
    )
    lean = make_plan("Median-rate plan", forecast_basis)
    buffered = make_plan("Conservative buffer plan", low_basis, conservative=True)
    delivery = make_plan("Maximum available capacity", "All entered lines across both shifts", use_all=True)
    if buffered["meets_target"]:
        recommended = buffered
        decision = "CAPACITY FIT · BUFFERED"
    elif lean["meets_target"]:
        recommended = lean
        decision = "TIGHT · MEDIAN ONLY"
    else:
        recommended = delivery
        decision = "RE-PLAN CAPACITY"

    return {
        "daily_target": daily_target,
        "available_lines": available_lines,
        "max_shifts": max_shifts,
        "shift_scenarios": shift_scenarios,
        "factory_shifts_per_day": FACTORY_SHIFTS_PER_DAY,
        "max_line_shifts": max_line_shifts,
        "shift_hours": shift_hours,
        "history_orders_used": benchmark["count"],
        "history_period_start": benchmark["start"],
        "history_period_end": benchmark["end"],
        "benchmark_style": benchmark["label"],
        **capacity,
        "decision": decision,
        "recommended": recommended,
        "plans": [lean, buffered, delivery],
        "staffing_basis": "Factory poster grade mix; required headcount only, not live availability.",
        "quality_target_reference": 97,
        "process_steps": [
            "Before each shift, verify the actual available headcount by grade against the required mix and confirm machine availability for the planned lines.",
            "Start the recommended line-shifts with the listed grade mix; assign named workers and operation stations using the factory supervisor's verified roster.",
            "Run first-piece approval and in-line quality checks before increasing line speed. Use 97% as the poster's quality target reference and record actual results.",
            "Track output by line at regular hourly intervals against that line-shift's daily target and its planned output range.",
            "At shift end, record actual good pieces, rejects, downtime and attendance; feed those actuals into the next capacity re-plan.",
        ],
        "planning_note": (
            "Output rates are pooled historical estimates per staffed line-shift; the source orders do not record separate line or shift results. "
            "Do not interpret equal per-line rates as equal observed line performance. The standard 17-operator grade mix is a staffing requirement, not a live attendance count."
        ),
        "machine_note": "Machine availability is not live-connected; verify required machines on the assigned lines and shifts.",
    }
