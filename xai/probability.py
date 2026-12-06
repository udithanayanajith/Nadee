"""Captum explanations for the deployed logistic acceptance model."""
import numpy as np
import pandas as pd
import torch
from captum.attr import IntegratedGradients


class _LogisticPipeline(torch.nn.Module):
    """Differentiable equivalent of the artifact's scaler and logistic classifier."""

    def __init__(self, estimator, output):
        super().__init__()
        steps = getattr(estimator, "steps", [])
        classifier = steps[-1][1] if steps else estimator
        if len(classifier.classes_) != 2 or list(classifier.classes_) != [0, 1]:
            raise ValueError("The acceptance artifact must classify classes [0, 1].")

        center = np.zeros(classifier.n_features_in_, dtype=np.float64)
        scale = np.ones(classifier.n_features_in_, dtype=np.float64)
        for _, transformer in steps[:-1]:
            if not hasattr(transformer, "scale_"):
                raise ValueError(
                    "The acceptance preprocessing must expose fitted scale_ values for Captum."
                )
            fitted_center = getattr(transformer, "mean_", None)
            fitted_scale = getattr(transformer, "scale_", None)
            if fitted_center is not None:
                center = center + np.asarray(fitted_center, dtype=np.float64) * scale
            if fitted_scale is not None:
                scale = scale * np.asarray(fitted_scale, dtype=np.float64)
        scale = np.where(scale == 0, 1.0, scale)

        self.register_buffer("center", torch.as_tensor(center, dtype=torch.float64))
        self.register_buffer("scale", torch.as_tensor(scale, dtype=torch.float64))
        self.register_buffer("coefficient", torch.as_tensor(classifier.coef_[0], dtype=torch.float64))
        self.register_buffer("intercept", torch.as_tensor(float(classifier.intercept_[0]), dtype=torch.float64))
        self.output = output

    def forward(self, values):
        standardized = (values - self.center) / self.scale
        log_odds = standardized @ self.coefficient + self.intercept
        return log_odds if self.output == "log_odds" else torch.sigmoid(log_odds)


def _captum_integrated_gradients(model, inputs, baseline):
    attribution = IntegratedGradients(model)
    return attribution.attribute(
        inputs,
        baselines=baseline,
        n_steps=128,
        method="gausslegendre",
        return_convergence_delta=True,
    )


def batch_acceptance_evidence(orders, reference, bundle, hours, shifts):
    """Score a cohort and compute the same probability attributions as the local report."""
    columns = bundle["features"]
    frame = pd.DataFrame([order.line_features(shifts, hours) for order in orders], columns=columns)
    baseline = torch.tensor(
        [[reference.line_features(shifts, hours)[feature] for feature in columns]], dtype=torch.float64
    )
    estimator = bundle["model"]
    model = _LogisticPipeline(estimator, "probability")
    probabilities = estimator.predict_proba(frame)[:, 1]
    limits = bundle["training_ranges"]
    low = pd.Series({key: value[0] for key, value in limits.items()})
    high = pd.Series({key: value[1] for key, value in limits.items()})
    outside = (~(frame.ge(low) & frame.le(high)).all(axis=1)).to_numpy()
    attributions = []
    for start in range(0, len(frame), 64):
        end = start + 64
        inputs = torch.as_tensor(frame.iloc[start:end].to_numpy(dtype=np.float64))
        if not np.allclose(model(inputs).detach().numpy(), probabilities[start:end], rtol=1e-11, atol=1e-12):
            raise ValueError("Captum preprocessing does not reproduce the packaged model for this evaluation batch.")
        result, _ = _captum_integrated_gradients(model, inputs, baseline)
        attributions.append(result.detach().numpy() * 100)
    return probabilities, outside, np.concatenate(attributions)


def explain_probability(order, reference, bundle, hours, shifts, wording):
    estimator = bundle["model"]
    columns = bundle["features"]
    cutoff = bundle["accept_threshold"]
    limits = bundle["training_ranges"]
    fields = list(type(order).model_fields)

    def frame(orders):
        return pd.DataFrame([item.line_features(shifts, hours) for item in orders], columns=columns)

    contrasts = [order.model_copy(update={key: getattr(reference, key)}) for key in fields]
    inputs = frame([reference, order, *contrasts])
    probabilities = estimator.predict_proba(inputs)[:, 1]
    baseline_probability, actual_probability = map(float, probabilities[:2])

    reference_tensor = torch.as_tensor(inputs.iloc[[0]].to_numpy(dtype=np.float64))
    submitted_tensor = torch.as_tensor(inputs.iloc[[1]].to_numpy(dtype=np.float64))
    probability_model = _LogisticPipeline(estimator, "probability")
    log_odds_model = _LogisticPipeline(estimator, "log_odds")
    torch_probabilities = probability_model(torch.cat((reference_tensor, submitted_tensor)))
    if not np.allclose(torch_probabilities.detach().cpu().numpy(), probabilities[:2], rtol=1e-11, atol=1e-12):
        raise ValueError("Captum logistic preprocessing does not reproduce the packaged pipeline probabilities.")
    probability_attr, probability_delta = _captum_integrated_gradients(
        probability_model, submitted_tensor, reference_tensor
    )
    log_odds_attr, log_odds_delta = _captum_integrated_gradients(
        log_odds_model, submitted_tensor, reference_tensor
    )

    probability_points = probability_attr.detach().cpu().numpy()[0] * 100.0
    log_odds_contributions = log_odds_attr.detach().cpu().numpy()[0]
    contributions = [
        {
            "feature": name,
            "reference": float(inputs.iloc[0][name]),
            "observed": float(inputs.iloc[1][name]),
            "log_odds_delta": float(log_odds_contributions[index]),
            "probability_points": float(probability_points[index]),
        }
        for index, name in enumerate(columns)
    ]
    contributions.sort(key=lambda row: abs(row["probability_points"]), reverse=True)

    changes = sorted([
        {
            "input": key,
            "observed": getattr(order, key),
            "comparison": getattr(reference, key),
            "submitted_value": getattr(order, key),
            "reference_value": getattr(reference, key),
            "observed_coverage": float(inputs.iloc[1]["line_capacity_coverage"]),
            "comparison_coverage": float(inputs.iloc[i + 2]["line_capacity_coverage"]),
            "observed_unit_value": float(inputs.iloc[1]["unit_value"]),
            "comparison_unit_value": float(inputs.iloc[i + 2]["unit_value"]),
            "submitted_probability": actual_probability,
            "comparison_probability": float(score),
            "effect_pp": 100.0 * (actual_probability - float(score)),
        }
        for i, (key, score) in enumerate(zip(fields, probabilities[2:]))
        if getattr(order, key) != getattr(reference, key)
    ], key=lambda row: abs(row["effect_pp"]), reverse=True)

    sentences = [wording["probability"].format(
        p=actual_probability,
        cutoff=cutoff,
        base=baseline_probability,
        decision="Accept" if actual_probability >= cutoff else "Reject",
    )]
    positive = sorted(
        (row for row in contributions if row["probability_points"] > 1e-8),
        key=lambda row: row["probability_points"], reverse=True,
    )[:2]
    negative = sorted(
        (row for row in contributions if row["probability_points"] < -1e-8),
        key=lambda row: row["probability_points"],
    )[:2]
    for row in positive:
        sentences.append(wording["ig_positive"].format(
            label=wording["labels"].get(row["feature"], row["feature"]),
            reference=row["reference"], observed=row["observed"],
            contribution=row["probability_points"],
        ))
    for row in negative:
        sentences.append(wording["ig_negative"].format(
            label=wording["labels"].get(row["feature"], row["feature"]),
            reference=row["reference"], observed=row["observed"],
            contribution=row["probability_points"],
        ))

    for row in changes[:3]:
        template = "effect_flat" if abs(row["effect_pp"]) < 0.005 else "effect"
        direction = "higher" if row["effect_pp"] > 0 else "lower"
        sentence = wording[template].format(
            label=wording["labels"][row["input"]],
            delta=abs(row["effect_pp"]),
            direction=direction,
            **row,
        )
        if row["observed_coverage"] != row["comparison_coverage"]:
            sentence += " " + wording["coverage_contrast"].format(**row)
        elif row["observed_unit_value"] != row["comparison_unit_value"]:
            sentence += " " + wording["value_contrast"].format(**row)
        sentences.append(sentence)

    # Keep the established search: enumerate in-range integer line/day pairs and
    # recompute every linked feature before asking the fitted model for a score.
    line_min, line_max = map(int, limits["assigned_lines"])
    day_min, day_max = map(int, limits["handover_days"])
    grid = [
        order.model_copy(update={"available_lines": line, "handover_days": day})
        for line in range(max(1, line_min), min(30, line_max) + 1)
        for day in range(max(1, day_min), day_max + 1)
    ]
    grid_frame = frame(grid)
    lo = pd.Series({key: value[0] for key, value in limits.items()})
    hi = pd.Series({key: value[1] for key, value in limits.items()})
    supported = (grid_frame.ge(lo) & grid_frame.le(hi)).all(axis=1)
    alternatives = []
    supported_scores = (
        estimator.predict_proba(grid_frame.loc[supported])[:, 1] if supported.any() else []
    )
    for index, score in zip(supported[supported].index, supported_scores):
        candidate = grid[index]
        if (score >= cutoff) == (actual_probability >= cutoff):
            continue
        distance = (
            abs(candidate.available_lines - order.available_lines) / max(line_max - line_min, 1)
            + abs(candidate.handover_days - order.handover_days) / max(day_max - day_min, 1)
        )
        alternatives.append({
            "lines": candidate.available_lines,
            "days": candidate.handover_days,
            "probability": float(score),
            "normalized_l1": distance,
        })
    best = min(alternatives, key=lambda item: (item["normalized_l1"], item["lines"], item["days"]), default=None)
    if best:
        sentences.append(wording["flip"].format(**best))
    elif supported.any():
        sentences.append(wording["no_flip"].format(n=int(supported.sum())))
    else:
        sentences.append(wording["no_support"])

    row = inputs.iloc[1]
    outside = [key for key in columns if not limits[key][0] <= row[key] <= limits[key][1]]
    if outside:
        sentences.append(wording["outside"].format(
            fields=", ".join(wording["labels"].get(key, key) for key in outside)
        ))

    reconstruction_error = abs(
        100.0 * (actual_probability - baseline_probability)
        - sum(item["probability_points"] for item in contributions)
    )
    return actual_probability, {
        "method": "Captum IntegratedGradients on the fitted logistic probability and log-odds outputs",
        "algorithm": "captum.attr.IntegratedGradients (128 Gauss-Legendre steps)",
        "captum_version": __import__("captum").__version__,
        "reference_inputs": reference.model_dump(),
        "reference_order": reference.model_dump(),
        "reference_probability": baseline_probability,
        "submitted_probability": actual_probability,
        "probability": actual_probability,
        "threshold": cutoff,
        "attributions": contributions,
        "captum_convergence_delta_log_odds": float(log_odds_delta.detach().cpu().reshape(-1)[0]),
        "captum_convergence_delta_probability": float(probability_delta.detach().cpu().reshape(-1)[0]),
        "probability_reconstruction_error_pp": reconstruction_error,
        "reconstruction_error_pp": reconstruction_error,
        "one_input_contrasts": changes,
        "outside_training_ranges": outside,
        "counterfactual_search": {
            "line_bounds": [line_min, line_max],
            "day_bounds": [day_min, day_max],
            "evaluated_in_range": int(supported.sum()),
            "decision_flips": len(alternatives),
            "nearest": best,
        },
        "sentences": sentences,
    }
