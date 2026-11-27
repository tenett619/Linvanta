"""Rolling-origin evaluation, exports and figures. All outputs stay in this directory."""
from collections import Counter, defaultdict
from datetime import date, timedelta
import csv
import hashlib
import importlib.metadata
import json
from pathlib import Path
import platform

import numpy as np

from models import forecast, NAMES

ROOT = Path(__file__).resolve().parent
RESULTS = ROOT / 'results'


def load_panel(file, skus, weeks):
    panel = np.full((len(skus), weeks), np.nan)
    sku_index = {sku: i for i, sku in enumerate(skus)}
    with file.open(newline='') as stream:
        for row in csv.DictReader(stream):
            i, j = sku_index[row['sku']], int(row['week_index'])
            qty = int(row['units'])
            if not 0 <= j < weeks or qty < 0 or not np.isnan(panel[i, j]):
                raise ValueError(f'Invalid weekly panel row: {row}')
            panel[i, j] = qty
    if not np.isfinite(panel).all():
        raise ValueError('Incomplete weekly panel')
    return panel


def mase_scale(history, horizon):
    """Mean absolute error of the preceding disjoint four-week total, in training."""
    block_count = len(history) // horizon
    if block_count < 2:
        return None
    blocks = history[-(block_count * horizon):].reshape(-1, horizon).sum(axis=1)
    average = float(np.abs(np.diff(blocks)).mean())
    return average if average > 0 else None


def metrics(rows):
    actual = sum(row['actual_units'] for row in rows)
    absolute = sum(abs(row['error_units']) for row in rows)
    signed = sum(row['error_units'] for row in rows)
    scaled = [abs(row['error_units']) / row['mase_scale'] for row in rows if row['mase_scale']]
    return dict(observations=len(rows), actual_units=actual, abs_error_units=absolute,
                signed_error_units=signed, wape_pct=100*absolute/actual if actual else None,
                mase=sum(scaled)/len(scaled) if scaled else None, mase_observations=len(scaled),
                bias_pct=100*signed/actual if actual else None)


def write_csv(name, rows):
    with (RESULTS / name).open('w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def draw(rows, skus):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.dates as mdates
    import matplotlib.pyplot as plt

    grouped = defaultdict(list)
    for row in rows:
        grouped[row['model']].append(row)

    def traces(ax, sku=None):
        for i, model in enumerate(NAMES):
            selected = [r for r in grouped[model] if sku is None or r['sku'] == sku]
            by_origin = defaultdict(lambda: [0., 0.])
            for r in selected:
                sums = by_origin[date.fromisoformat(r['origin'])]
                sums[0] += r['actual_units']
                sums[1] += r['forecast_units']
            dates = list(by_origin)
            if i == 0:
                ax.plot(dates, [v[0] for v in by_origin.values()], color='#17233a', lw=2.2, label='Actual')
            ax.plot(dates, [v[1] for v in by_origin.values()], lw=1.25, ls='--', label=model)
        ax.set_ylabel('Four-week units')
        ax.xaxis.set_major_locator(mdates.MonthLocator())
        ax.xaxis.set_major_formatter(mdates.DateFormatter('%b %Y'))
        ax.grid(axis='y', alpha=.2)

    fig, ax = plt.subplots(figsize=(11, 5), layout='constrained')
    traces(ax)
    ax.set_title(f'Actual vs forecast · {len(skus)} UK retail SKUs')
    ax.set_xlabel('Forecast origin · four-week windows overlap')
    ax.legend(ncol=5, loc='upper center', bbox_to_anchor=(.5, -.2), frameon=False)
    fig.savefig(RESULTS / 'actual_vs_predicted.png', dpi=155)
    plt.close(fig)

    fig, axes = plt.subplots(2, 2, figsize=(12, 7), sharex=True, layout='constrained')
    for ax, sku in zip(axes.flat, skus[:4]):
        traces(ax, sku)
        ax.set_title(sku)
    axes[0, 0].legend(fontsize=8, ncol=2, frameon=False)
    fig.suptitle('Actual vs forecast · four highest-ranked SKUs at the first origin')
    fig.supxlabel('Forecast origin · four-week windows overlap')
    fig.savefig(RESULTS / 'actual_vs_predicted_skus.png', dpi=155)
    plt.close(fig)


def main():
    cfg = json.loads((ROOT / 'config.json').read_text())
    audit = json.loads((RESULTS / 'data_audit.json').read_text())
    skus, weeks = audit['selected_skus'], audit['weeks']
    start = date.fromisoformat(cfg['first_week'])
    horizon = cfg['horizon_weeks']
    panel_path = ROOT / 'data/processed/weekly_sales.csv'
    assert hashlib.sha256(panel_path.read_bytes()).hexdigest() == audit['weekly_sales_sha256']
    panel = load_panel(panel_path, skus, weeks)
    predictions, folds, fit_events = [], [], []
    first_origin = weeks - horizon - cfg['holdout_origins'] + 1
    assert first_origin == audit['first_origin_index']
    def week(i):
        return (start + timedelta(weeks=i)).isoformat()

    for origin in range(first_origin, weeks - horizon + 1):
        values, evidence = forecast(panel, origin, cfg)
        assert evidence['latest_training_label_end_exclusive'] <= origin
        actual = panel[:, origin:origin + horizon].sum(axis=1)
        scales = [mase_scale(row[:origin], horizon) for row in panel]
        folds.append(dict(origin=week(origin), training_weeks=origin,
                          train_end_exclusive=week(origin), target_end_exclusive=week(origin+horizon),
                          xgb_training_rows=evidence['xgb_training_rows'],
                          xgb_latest_label_end_exclusive=week(evidence['latest_training_label_end_exclusive'])))
        fit_events.extend(dict(origin=week(origin), sku=skus[i], category=kind, message=msg)
                          for i, kind, msg in evidence['ets_warnings'])
        for model in NAMES:
            assert np.isfinite(values[model]).all() and (values[model] >= 0).all()
            for i, sku in enumerate(skus):
                pred = float(values[model][i])
                predictions.append(dict(origin=week(origin), target_end_exclusive=week(origin + horizon),
                                        sku=sku, model=model, actual_units=float(actual[i]), forecast_units=pred,
                                        error_units=pred - float(actual[i]), mase_scale=scales[i]))
        print('Evaluated', week(origin), flush=True)

    by_model, by_sku = defaultdict(list), defaultdict(list)
    for row in predictions:
        by_model[row['model']].append(row)
        by_sku[row['model'], row['sku']].append(row)
    summary = [dict(model=m, **metrics(by_model[m])) for m in NAMES]
    write_csv('model_comparison.csv', summary)
    write_csv('sku_metrics.csv', [dict(model=m, sku=s, **metrics(by_sku[m, s])) for m in NAMES for s in skus])
    write_csv('predictions.csv', predictions)
    write_csv('folds.csv', folds)
    (RESULTS / 'run_metadata.json').write_text(json.dumps(dict(
        python=platform.python_version(), platform=platform.platform(), config=cfg,
        dependencies={n: importlib.metadata.version(n) for n in
                      ('numpy', 'python-calamine', 'statsmodels', 'xgboost', 'matplotlib')},
        warning_counts=dict(Counter(e['category'] for e in fit_events)), ets_fit_warnings=fit_events,
        prediction_rows=len(predictions), origins=len(folds)), indent=2) + '\n')
    draw(predictions, skus)
    print(json.dumps(summary, indent=2))


if __name__ == '__main__':
    main()
