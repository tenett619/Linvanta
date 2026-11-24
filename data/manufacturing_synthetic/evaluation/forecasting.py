"""Train and compare forecasters on three independent weekly panels."""

from collections import defaultdict
import csv
from dataclasses import dataclass
from datetime import date, timedelta
from statistics import mean

import numpy as np

from forecast_protocol import forecast_metrics, walk_forward
from models import DirectDesign, MODELS, univariate


TARGETS = {
    "finished_demand": ("weekly_demand", "ordered_qty"),
    "actual_fulfillment": ("weekly_fulfillment", "delivered_qty"),
    "raw_consumption": ("weekly_consumption", "consumed_qty"),
}
HORIZONS = (1, 4)
VALIDATION_ORIGINS = 15


def records(directory, table):
    with (directory / f"{table}.csv").open(newline="", encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


@dataclass(frozen=True)
class Panel:
    skus: tuple
    units: tuple
    values: np.ndarray
    start: date


def load_panel(directory, target, start, weeks):
    table, field = TARGETS[target]
    rows = records(directory, table)
    skus = tuple(sorted({row["sku"] for row in rows}))
    units = {}
    values = {}
    for row in rows:
        sku, unit, day = row["sku"], row["stock_uom"], date.fromisoformat(row["week_start"])
        if units.setdefault(sku, unit) != unit or (day, sku) in values:
            raise ValueError("Duplicate SKU week or inconsistent unit")
        values[day, sku] = float(row[field])
    expected = {(start + timedelta(weeks=week), sku) for sku in skus for week in range(weeks)}
    if not skus or set(values) != expected:
        raise ValueError("Target table does not contain the full weekly panel")
    matrix = np.array([[values[start + timedelta(weeks=week), sku] for week in range(weeks)] for sku in skus])
    if not np.all(np.isfinite(matrix)) or np.any(matrix < 0):
        raise ValueError("Invalid target quantities")
    return Panel(skus, tuple(units[sku] for sku in skus), matrix, start)


def validation_wape(actual, pred, units):
    # Average across stock UOMs, with volume-weighted WAPE only within a UOM.
    scores = []
    for unit in sorted(set(units)):
        mask = np.array([value == unit for value in units])
        total = actual[:, mask].sum()
        if total:
            scores.append(float(np.abs(pred[:, mask] - actual[:, mask]).sum() / total))
    if not scores:
        raise ValueError("Validation target has no positive volume")
    return mean(scores)


def validation_score(panel, origins, predictions):
    return {
        horizon: validation_wape(
            np.array([panel.values[:, t:t + horizon].sum(axis=1) for t in origins]),
            np.array([predictions[t][:, :horizon].sum(axis=1) for t in origins]),
            panel.units,
        )
        for horizon in HORIZONS
    }


def evaluate(panel, target, training_weeks):
    model_predictions = {}
    tuning = {}
    validation_origins = range(training_weeks - 3 - VALIDATION_ORIGINS, training_weeks - 3)
    test_origins = range(training_weeks, panel.values.shape[1])
    design = DirectDesign(panel.values, panel.start, panel.units)
    validation_scores = {}
    for model in MODELS:
        if model == "Moving Average":
            options = [{"ma_window": width} for width in (4, 8)]
        elif model == "ETS":
            options = [{"ets_trend": trend} for trend in (False, True)]
        else:
            options = [{}]

        def predict(t, params):
            if model.startswith("XGBoost"):
                return design.predict(t, pooled=model == "XGBoost pooled")
            return univariate(model, panel.values[:, :t], 4, **params)

        candidates = [(params, validation_score(panel, validation_origins,
                                                {t: predict(t, params) for t in validation_origins}))
                      for params in options]
        selected, scores = min(candidates, key=lambda option: mean(option[1].values()))
        tuning[model] = {"selected": selected, "candidates": [
            {"parameters": params, "wape_by_horizon": scores} for params, scores in candidates
        ]}
        validation_scores[model] = scores
        model_predictions[model] = {t: predict(t, selected) for t in test_origins}

    rows = []
    for horizon in HORIZONS:
        folds = walk_forward(panel.start, panel.values.shape[1], training_weeks, horizon)
        for t, fold in zip(range(training_weeks, panel.values.shape[1] - horizon + 1), folds, strict=True):
            for model, times in model_predictions.items():
                estimate = times[t][:, :horizon].sum(axis=1)
                realized = panel.values[:, t:t + horizon].sum(axis=1)
                for sku, uom, actual, forecast in zip(panel.skus, panel.units, realized, estimate, strict=True):
                    rows.append({
                        "classification": "SYNTHETIC", "target": target, "model": model, "sku": sku, "uom": uom,
                        **fold, "actual": float(actual), "forecast": round(float(forecast), 8),
                    })
    return rows, model_predictions, tuning, validation_scores


def summarize(rows):
    groups = defaultdict(list)
    for row in rows:
        scope = row["target"], row["model"], row["horizon_weeks"], row["uom"]
        groups[(*scope, row["sku"], "sku")].append(row)
        groups[(*scope, "", "unit_overall")].append(row)
    results = []
    for (target, model, horizon, uom, sku, level), group in sorted(groups.items()):
        metrics = forecast_metrics((x["actual"] for x in group), (x["forecast"] for x in group))
        results.append({
            "classification": "SYNTHETIC", "target": target, "model": model, "horizon_weeks": horizon,
            "uom": uom, "sku": sku, "level": level, "observations": len(group),
            **{key: float(value) if value is not None else None for key, value in metrics.items()},
        })
    return results
