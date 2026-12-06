"""Decompose the fitted ensemble on the actual decision paths, then trace rate postprocessing."""
import numpy as np


def explain_rate(model, reference, style, inputs, smv, hours, outside, wording):
    benchmark = reference["styles"][style]
    if outside:
        return {"method": "Trimmed historical benchmark", "out_of_range": outside,
                "orders": benchmark["count"], "standard_minutes": benchmark["minutes"],
                "sentence": wording["benchmark"].format(style=benchmark["label"], n=benchmark["count"],
                    fields=", ".join(wording["labels"].get(k, k) for k in outside),
                    minutes=benchmark["minutes"][1], smv=smv)}
    ensemble = model["model"]
    vector = inputs.to_numpy(dtype=np.float32)[0]
    names = model["features"]
    effects = dict.fromkeys(names, 0.0)
    baseline = float(ensemble.init_.constant_.item())
    for fitted_tree in ensemble.estimators_[:, 0]:
        tree = fitted_tree.tree_
        node = 0
        baseline += ensemble.learning_rate * tree.value[0, 0, 0]
        while tree.children_left[node] != tree.children_right[node]:
            index = tree.feature[node]
            child = tree.children_left[node] if vector[index] <= tree.threshold[node] else tree.children_right[node]
            effects[names[index]] += ensemble.learning_rate * (tree.value[child, 0, 0] - tree.value[node, 0, 0])
            node = child
    predicted = float(ensemble.predict(inputs)[0])
    ranked = sorted(effects.items(), key=lambda item: abs(item[1]), reverse=True)
    bounds = model["style_target_bounds"].get(style)
    lower, upper = (bounds["p05"], bounds["p95"]) if bounds else reference["global_bounds"]
    quantiles = model["residual_quantiles"]
    postprocessing = {}
    for key in ("p10", "p50", "p90"):
        adjusted = float(np.clip(predicted + quantiles[key], lower, upper))
        postprocessing[key] = {"residual_minutes": quantiles[key], "adjusted_minutes": adjusted,
                               "pieces": adjusted * (hours / 8) / smv}
    driver, impact = ranked[0]
    sentence = wording["tree"].format(label=wording["labels"][driver], change=abs(impact),
                direction="added" if impact >= 0 else "removed", baseline=baseline,
                predicted=predicted, smv=smv, rate=postprocessing["p50"]["pieces"])
    return {"method": "Exact path decomposition of boosted regression trees",
            "root_baseline_minutes": float(baseline), "feature_minutes": {k: float(v) for k, v in ranked},
            "predicted_standard_minutes": predicted, "style_clip_minutes": [lower, upper],
            "reconstruction_error_minutes": abs(float(baseline + sum(effects.values())) - predicted),
            "residual_adjustment": postprocessing, "sentence": sentence}
