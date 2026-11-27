"""Check the full evaluation grid and independently recompute exported metrics."""
from collections import defaultdict
import csv
from datetime import date, timedelta
from math import isclose, isfinite
from pathlib import Path

from benchmark import NAMES
from preprocess import CONFIG, sha

ROOT = Path(__file__).resolve().parent
RESULTS = ROOT / 'results'


def csv_rows(name):
    with (RESULTS / name).open(newline='') as stream:
        return list(csv.DictReader(stream))


def confirm_metrics(summary, rows):
    actual = sum(float(row['actual_units']) for row in rows)
    errors = [float(row['forecast_units']) - float(row['actual_units']) for row in rows]
    scaled = [abs(error) / float(row['mase_scale'])
              for row, error in zip(rows, errors, strict=True) if row['mase_scale']]
    assert int(summary['observations']) == len(rows)
    assert int(summary['mase_observations']) == len(scaled)
    expected = dict(actual_units=actual, abs_error_units=sum(map(abs, errors)),
                    signed_error_units=sum(errors),
                    wape_pct=100 * sum(map(abs, errors)) / actual if actual else None,
                    bias_pct=100 * sum(errors) / actual if actual else None,
                    mase=sum(scaled) / len(scaled) if scaled else None)
    for key, value in expected.items():
        if value is None:
            assert not summary[key], key
        else:
            assert isclose(float(summary[key]), value, abs_tol=1e-9), (key, summary[key], value)


def main():
    folds, predictions = csv_rows('folds.csv'), csv_rows('predictions.csv')
    summary, sku_metrics = csv_rows('model_comparison.csv'), csv_rows('sku_metrics.csv')
    assert len(folds) == CONFIG['holdout_origins']
    origins = [date.fromisoformat(row['origin']) for row in folds]
    skus = sorted({row['sku'] for row in predictions})
    assert len(skus) == CONFIG['maximum_skus']
    assert len(summary) == len(NAMES) and len(sku_metrics) == len(skus) * len(NAMES)
    assert len(predictions) == len(folds) * len(skus) * len(NAMES)
    origin_sku = {}
    model_rows, sku_rows = defaultdict(list), defaultdict(list)
    keys = set()
    origin_end_dates = {}
    for i, (origin, fold) in enumerate(zip(origins, folds, strict=True)):
        assert origin.weekday() == 0 and (not i or origin == origins[i-1] + timedelta(weeks=1))
        assert date.fromisoformat(fold['xgb_latest_label_end_exclusive']) <= origin
        assert date.fromisoformat(fold['train_end_exclusive']) == origin
        origin_end_dates[fold['origin']] = (origin + timedelta(weeks=CONFIG['horizon_weeks'])).isoformat()
        assert origin_end_dates[fold['origin']] == fold['target_end_exclusive']
    for row in predictions:
        base = row['origin'], row['sku']
        key = (*base, row['model'])
        actual, predicted = float(row['actual_units']), float(row['forecast_units'])
        assert key not in keys and row['model'] in NAMES and row['origin'] in origin_end_dates
        assert origin_end_dates[row['origin']] == row['target_end_exclusive']
        assert actual >= 0 and actual.is_integer() and isfinite(predicted) and predicted >= 0
        provenance = row['actual_units'], row['mase_scale'], row['target_end_exclusive']
        assert origin_sku.setdefault(base, provenance) == provenance
        keys.add(key)
        model_rows[row['model']].append(row)
        sku_rows[row['model'], row['sku']].append(row)
    for row in summary:
        confirm_metrics(row, model_rows[row['model']])
    for row in sku_metrics:
        confirm_metrics(row, sku_rows[row['model'], row['sku']])
    print(f'{len(folds)} folds, {len(predictions)} predictions, {len(sku_metrics)} SKU metrics and {len(summary)} model metrics reconciled.')
    for path in sorted(RESULTS.iterdir()):
        if path.is_file():
            print(f'{sha(path)}  {path.name}')


if __name__ == '__main__':
    main()
