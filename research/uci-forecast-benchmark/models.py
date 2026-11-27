"""Forecast four-week totals using origin-local history."""
import warnings
import numpy as np
from statsmodels.tsa.exponential_smoothing.ets import ETSModel
from xgboost import DMatrix, train

NAMES = ('Seasonal Naive', 'Moving Average', 'ETS', 'XGBoost')
MIN_FEATURE_WEEKS = 13


def features(history, sku_index):
    end = len(history)
    lag_values = [history[-lag] if end >= lag else np.nan for lag in (1, 2, 4, 8, 13, 26, 52)]
    year_total = np.sum(history[-52:-48]) if end >= 52 else np.nan
    phase = 2 * np.pi * (end % 52) / 52
    return [sku_index, *lag_values, *[np.mean(history[-n:]) for n in (4, 8, 13)],
            np.std(history[-8:]), year_total, np.sin(phase), np.cos(phase)]


def supervised(panel, origin, horizon):
    """Exclude any label that would finish after the prediction origin."""
    x, y, latest_label_end = [], [], None
    for i, sales in enumerate(panel):
        for end in range(MIN_FEATURE_WEEKS, origin - horizon + 1):
            x.append(features(sales[:end], i))
            y.append(np.sum(sales[end:end + horizon]))
            latest_label_end = end + horizon
    return np.asarray(x), np.asarray(y), latest_label_end


def forecast(panel, origin, cfg):
    horizon = cfg['horizon_weeks']
    season = cfg['season_weeks']
    history = panel[:, :origin]
    if not (0 < horizon <= season <= origin):
        raise ValueError('Seasonal naive forecast needs a complete historical seasonal window')
    seasonal = history[:, origin - season:origin - season + horizon].sum(axis=1)
    moving = history[:, -cfg['moving_average_weeks']:].mean(axis=1) * horizon
    ets, fit_warnings = [], []
    for i, values in enumerate(history):
        with warnings.catch_warnings(record=True) as events:
            warnings.simplefilter('always')
            fit = ETSModel(values, error='add').fit(disp=False, maxiter=200)
            ets.append(np.maximum(fit.forecast(horizon), 0).sum())
        fit_warnings.extend((i, type(event.message).__name__, str(event.message)) for event in events)
    x, y, latest_label_end = supervised(history, origin, horizon)
    xgb = train(dict(max_depth=3, eta=.05, min_child_weight=8, subsample=1.,
                     colsample_bytree=1., objective='reg:squarederror',
                     tree_method='hist', nthread=1, seed=cfg['seed']),
                DMatrix(x, label=y, nthread=1), num_boost_round=140)
    prediction_rows = np.asarray([features(values, i) for i, values in enumerate(history)])
    predicted = xgb.predict(DMatrix(prediction_rows, nthread=1))
    return dict(zip(NAMES, (seasonal, moving, np.asarray(ets), np.maximum(predicted, 0)))), dict(
        xgb_training_rows=len(y), latest_training_label_end_exclusive=latest_label_end, ets_warnings=fit_warnings)
