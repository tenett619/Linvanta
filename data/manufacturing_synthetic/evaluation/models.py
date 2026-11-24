"""Model adapters. Predictions at origin t can use observations through t-1."""

from math import pi
from datetime import timedelta
import warnings

import numpy as np
from statsmodels.tools.sm_exceptions import ConvergenceWarning
from statsmodels.tsa.holtwinters import ExponentialSmoothing
import xgboost as xgb


MODELS = (
    "Last observation", "Moving Average", "ETS", "XGBoost pooled", "XGBoost individual",
)
XGB_PARAMS = {
    "objective": "reg:squarederror", "eta": 0.06, "max_depth": 2,
    "min_child_weight": 5, "lambda": 4, "tree_method": "hist", "max_bin": 64,
    "nthread": 1, "seed": 7041, "verbosity": 0,
}
XGB_ROUNDS = 40
WARMUP = 12


def features(history, target_date, uom_code):
    """Return scaled lags and calendar features without inspecting the target."""
    scale = max(float(np.mean(history[-8:])), 1.0)
    lags = [history[-lag] / scale for lag in (1, 2, 3, 4, 8, 12)]
    means = [np.mean(history[-width:]) / scale for width in (4, 8, 12)]
    year_fraction = (target_date.timetuple().tm_yday - 1) / 365.25
    return [
        *lags, *means, np.std(history[-8:]) / scale, np.log1p(scale),
        np.sin(2 * pi * year_fraction), np.cos(2 * pi * year_fraction),
        float(target_date.month == 11), float(target_date.month == 2), *uom_code,
    ], scale


def univariate(model, values, horizon, *, ma_window=8, ets_trend=False):
    rows = []
    for history in values:
        if model == "Last observation":
            estimate = [history[-1]] * horizon
        elif model == "Moving Average":
            estimate = [np.mean(history[-ma_window:])] * horizon
        elif np.ptp(history) == 0:
            estimate = [history[-1]] * horizon
        else:
            scale = max(np.mean(history), 1)
            estimator = ExponentialSmoothing(
                history / scale, trend="add" if ets_trend else None, damped_trend=ets_trend,
                initialization_method="estimated",
            )
            # Normalization improves numerical conditioning across stock UOMs.
            # Try another optimizer only on a convergence failure, on the same prefix.
            for method in ("SLSQP", "L-BFGS-B"):
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore", ConvergenceWarning)
                    fitted = estimator.fit(method=method)
                if fitted.mle_retvals is not None and fitted.mle_retvals.success:
                    estimate = fitted.forecast(horizon) * scale
                    break
            else:
                raise RuntimeError(f"ETS optimization failed: {fitted.mle_retvals.message}")
        rows.append(estimate)
    return np.maximum(np.asarray(rows, dtype=float), 0)


class DirectDesign:
    """Cache direct-horizon inputs; target inclusion is gated at fit time."""

    def __init__(self, panel, start, units, horizon=4):
        self.panel = panel
        self.designs = []
        unit_types = sorted(set(units))
        n_skus, weeks = panel.shape
        for lead in range(horizon):
            by_sku, scales = [], []
            for series, unit in zip(panel, units, strict=True):
                unit_code = [float(unit == option) for option in unit_types]
                data, scales_for_sku = zip(*(
                    features(series[:as_of], start + timedelta(weeks=as_of + lead), unit_code)
                    for as_of in range(WARMUP, weeks)
                ))
                by_sku.append(data)
                scales.append(scales_for_sku)
            self.designs.append((np.array(by_sku), np.array(scales)))
        self.sku_codes = np.eye(n_skus)

    def fit_arrays(self, origin, lead):
        inputs, scales = self.designs[lead]
        # For lead 0 at historical origin s the label is at s; for lead 3
        # the label is s+3. Every training label must be strictly before origin.
        training_rows = origin - lead - WARMUP
        if training_rows <= 0:
            raise ValueError("Insufficient history for direct XGBoost training")
        observed = self.panel[:, WARMUP + lead:origin]
        return (
            inputs[:, :training_rows], observed / scales[:, :training_rows],
            inputs[:, origin - WARMUP], scales[:, origin - WARMUP],
        )

    def predict(self, origin, *, pooled):
        predictions = []
        for lead in range(len(self.designs)):
            train, target, predict, scale = self.fit_arrays(origin, lead)
            if pooled:
                repeated = np.broadcast_to(self.sku_codes[:, None, :], (*train.shape[:2], len(scale)))
                fitted = boost(np.concatenate((train, repeated), axis=2).reshape(target.size, -1), target.reshape(-1))
                normalized = fitted.inplace_predict(np.column_stack((predict, self.sku_codes)))
            else:
                normalized = np.array([
                    boost(mat, labels).inplace_predict(features_at_origin[None, :])[0]
                    for mat, labels, features_at_origin in zip(train, target, predict, strict=True)
                ])
            predictions.append(np.maximum(normalized * scale, 0))
        return np.column_stack(predictions)


def boost(train, label):
    return xgb.train(XGB_PARAMS, xgb.DMatrix(train, label=label, nthread=1), num_boost_round=XGB_ROUNDS)
