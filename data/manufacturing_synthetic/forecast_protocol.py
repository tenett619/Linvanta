"""Create walk-forward windows and score future forecasts. No fitting happens here."""

import argparse
from datetime import date, timedelta
from decimal import Decimal
import json


def walk_forward(start, weeks=104, training_weeks=78, horizon_weeks=1):
    """Expand training through the week before origin and emit only complete targets."""
    if start.weekday() != 0 or not 0 < training_weeks < weeks or not 1 <= horizon_weeks <= weeks - training_weeks:
        raise ValueError("Expected a Monday start with valid training and test lengths")
    for week in range(training_weeks, weeks - horizon_weeks + 1):
        origin = start + timedelta(weeks=week)
        yield {
            "train_start": str(start),
            "train_through": str(origin - timedelta(days=1)),
            "forecast_origin": str(origin),
            "target_through": str(origin + timedelta(weeks=horizon_weeks, days=-1)),
            "horizon_weeks": horizon_weeks,
        }


def nonnegative(value):
    amount = Decimal(str(value))
    if not amount.is_finite() or amount < 0:
        raise ValueError("Quantities must be finite and nonnegative")
    return amount


def forecast_metrics(actual, forecast):
    """Score equal-length series at a single SKU and horizon."""
    pairs = [(nonnegative(a), nonnegative(f)) for a, f in zip(actual, forecast, strict=True)]
    if not pairs:
        raise ValueError("Cannot score an empty series")
    absolute = sum(abs(f - a) for a, f in pairs)
    demand = sum(a for a, _ in pairs)
    return {
        "mae": absolute / len(pairs),
        "wape": absolute / demand if demand else None,
        "forecast_bias": sum(f - a for a, f in pairs) / demand if demand else None,
    }


def stockout_rate(demand_and_unmet):
    """Share of demand-positive SKU-weeks with unmet new demand, as a fraction."""
    eligible = stockouts = 0
    for demand, unmet in demand_and_unmet:
        demand, unmet = nonnegative(demand), nonnegative(unmet)
        if unmet > demand:
            raise ValueError("Unmet new demand cannot exceed new demand")
        eligible += demand > 0
        stockouts += unmet > 0
    return Decimal(stockouts) / eligible if eligible else None


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", type=date.fromisoformat, default=date(2024, 11, 18))
    parser.add_argument("--horizon", type=int, choices=(1, 4), default=1)
    args = parser.parse_args()
    print(json.dumps(list(walk_forward(args.start, horizon_weeks=args.horizon)), indent=2))
