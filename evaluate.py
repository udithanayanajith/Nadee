"""Evaluate fitted models and explanation evidence on chronological factory data."""
import argparse
import csv
import json
import math
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from statistics import median, mode

import numpy as np
from sklearn.metrics import brier_score_loss, roc_auc_score

from capacity import FACTORY_SHIFTS_PER_DAY
from schemas import Order
from service import PredictionService
from xai.planning import RAW_INPUTS, plan_outputs
from xai.probability import batch_acceptance_evidence


@dataclass(frozen=True)
class Observation:
    assessed_on: date
    order: Order
    accepted: int
    actual_rate: float | None


def read_observations(path):
    with path.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        required = {"order_id", "assessed_on", "accepted", *Order.model_fields}
        missing = required.difference(reader.fieldnames or ())
        if missing:
            raise ValueError("Missing CSV columns: " + ", ".join(sorted(missing)))
        seen = set()
        for row in reader:
            try:
                order_id = row["order_id"].strip()
                if not order_id or order_id in seen:
                    raise ValueError("order_id must be nonempty and unique")
                assessed_on = date.fromisoformat(row["assessed_on"].strip())
                accepted = int(row["accepted"])
                if accepted not in (0, 1):
                    raise ValueError("accepted must be 0 or 1")
                actual_text = (row.get("actual_pieces_per_line_shift") or "").strip()
                actual_rate = float(actual_text) if actual_text else None
                if actual_rate is not None and (not math.isfinite(actual_rate) or actual_rate < 0):
                    raise ValueError("actual_pieces_per_line_shift must be finite and nonnegative")
                order = Order.model_validate(row)
            except (AttributeError, TypeError, ValueError) as error:
                raise ValueError(f"CSV line {reader.line_num}: {error}") from error
            seen.add(order_id)
            yield Observation(assessed_on, order, accepted, actual_rate)


def reference_from_earlier_orders(observations):
    values = {field: [getattr(item.order, field) for item in observations] for field in RAW_INPUTS}
    return Order(
        order_quantity=round(median(values["order_quantity"])),
        handover_days=round(median(values["handover_days"])),
        required_smv_total=median(values["required_smv_total"]),
        order_value=median(values["order_value"]),
        available_lines=round(median(values["available_lines"])),
        style=mode(values["style"]),
        priority=mode(values["priority"]),
    )


def acceptance_metrics(labels, scores, threshold):
    reliability = []
    bin_ids = np.minimum((scores * 10).astype(int), 9)
    for index in range(10):
        selected = bin_ids == index
        if selected.any():
            reliability.append({
                "interval": [index / 10, (index + 1) / 10],
                "orders": int(selected.sum()),
                "mean_score": float(scores[selected].mean()),
                "observed_acceptance": float(labels[selected].mean()),
            })
    return {
        "brier_score": float(brier_score_loss(labels, scores)),
        "roc_auc": float(roc_auc_score(labels, scores)) if len(np.unique(labels)) == 2 else None,
        "accuracy_at_packaged_threshold": float(np.mean((scores >= threshold) == labels)),
        "packaged_threshold": threshold,
        "reliability_bins": reliability,
    }


def feature_summary(names, values):
    return [
        {"feature": names[index], "mean_signed_effect": float(values[:, index].mean()),
         "mean_absolute_effect": float(np.abs(values[:, index]).mean())}
        for index in np.argsort(-np.abs(values).mean(axis=0), kind="stable")
    ]


def top_feature_overlap(first, second):
    def top(values):
        ranks = np.argsort(-np.abs(values), kind="stable")[:3]
        return {index for index in ranks if abs(values[index]) > 1e-8}
    left, right = top(first), top(second)
    return len(left & right) / max(len(left), len(right)) if left or right else 1.0


def evaluate(observations, holdout_from, service):
    earlier = [item for item in observations if item.assessed_on < holdout_from]
    holdout = [item for item in observations if item.assessed_on >= holdout_from]
    if not holdout:
        raise ValueError("The CSV contains no orders on or after the holdout date.")
    orders = [item.order for item in holdout]
    hours = service.reference["shift_hours"]
    scores, outside, acceptance = batch_acceptance_evidence(
        orders, service.baseline, service.line, hours, FACTORY_SHIFTS_PER_DAY
    )
    stability = None
    alternate_reference = None
    if earlier:
        alternate_reference = reference_from_earlier_orders(earlier)
        _, _, alternate = batch_acceptance_evidence(
            orders, alternate_reference, service.line, hours, FACTORY_SHIFTS_PER_DAY
        )
        stability = np.array([top_feature_overlap(a, b) for a, b in zip(acceptance, alternate)])

    plans = [service.plan(order, schedule=False) for order in orders]
    targets = tuple(plan_outputs(plans[0]))
    planner_effects = np.empty((len(orders), len(targets), len(RAW_INPUTS)))
    capacity_rows = []
    for position, (item, plan) in enumerate(zip(holdout, plans)):
        original = plan_outputs(plan)
        for index, field in enumerate(RAW_INPUTS):
            reference_value = getattr(service.baseline, field)
            if getattr(item.order, field) == reference_value:
                planner_effects[position, :, index] = 0
                continue
            replayed = service.plan(item.order.model_copy(update={field: reference_value}), schedule=False)
            replay = plan_outputs(replayed)
            planner_effects[position, :, index] = [original[key] - replay[key] for key in targets]
        if item.actual_rate is not None:
            capacity_rows.append({
                "absolute_error": abs(item.actual_rate - plan["rate_median"]),
                "covered": plan["rate_low"] <= item.actual_rate <= plan["rate_high"],
            })

    def summarize(indices):
        return {
            "orders": len(indices),
            "acceptance_outside_training_range": int(outside[indices].sum()),
            "capacity_benchmark_orders": sum(bool(plans[index]["outside_capacity_range"]) for index in indices),
            "acceptance_probability_points": feature_summary(service.line["features"], acceptance[indices]),
            "planner_effects": {
                target: feature_summary(RAW_INPUTS, planner_effects[indices, index, :])
                for index, target in enumerate(targets)
            },
            "mean_top_three_acceptance_overlap": float(stability[indices].mean()) if stability is not None else None,
        }

    styles = [order.style for order in orders]
    statuses = [plan["decision"] for plan in plans]
    return {
        "holdout_from_inclusive": holdout_from.isoformat(),
        "earlier_reference_orders": len(earlier),
        "holdout_orders": len(orders),
        "acceptance": acceptance_metrics(np.array([item.accepted for item in holdout]), scores,
                                         service.line["accept_threshold"]),
        "capacity": {
            "orders_with_observed_output": len(capacity_rows),
            "mae_pieces_per_line_shift": float(np.mean([row["absolute_error"] for row in capacity_rows])) if capacity_rows else None,
            "empirical_output_range_coverage": float(np.mean([row["covered"] for row in capacity_rows])) if capacity_rows else None,
        },
        "explanations": {
            "packaged_reference": service.baseline.model_dump(),
            "earlier_order_reference": alternate_reference.model_dump() if alternate_reference else None,
            "overall": summarize(np.arange(len(orders))),
            "by_style": {style: summarize(np.flatnonzero(np.array(styles) == style)) for style in sorted(set(styles))},
            "by_capacity_status": {
                status: summarize(np.flatnonzero(np.array(statuses) == status)) for status in sorted(set(statuses))
            },
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv_path", type=Path)
    parser.add_argument("--holdout-from", required=True, type=date.fromisoformat)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.csv_path.resolve() == args.output.resolve():
        parser.error("Output must be a different path from the input CSV.")
    try:
        observations = list(read_observations(args.csv_path))
        result = evaluate(observations, args.holdout_from, PredictionService())
        args.output.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
